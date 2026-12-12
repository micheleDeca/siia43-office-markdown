-- Pandoc sempre acceso: lo avvia pandoc_adapter.py con "pandoc lua pandoc_server.lua FILTRO".
-- Avviarlo per ogni documento costa più della conversione.
--
-- Richiesta:  "FORMATO BYTE\n" e poi il contenuto del file
-- Risposta:   "ok|error BYTE_TESTO BYTE_AVVISI\n" e poi testo e avvisi, uno per riga

local filter = arg[1]
local options = pandoc.WriterOptions { wrap_text = 'none' }

local function convert(data, format)
  -- l'ultimo argomento vuoto chiude il lettore in una sandbox: niente disco e niente rete
  local doc = pandoc.read(data, format, nil, {})
  return pandoc.write(pandoc.utils.run_lua_filter(doc, filter), 'gfm', options)
end

while true do
  local request = io.read('l')
  if not request then break end
  local format, size = request:match('^(%w+) (%d+)$')
  local data = size == '0' and '' or io.read(tonumber(size))
  local messages, ok, result = pandoc.log.silence(pcall, convert, data, format)
  data = nil
  local warnings = {}
  for i, message in ipairs(messages) do
    if i > 20 then break end
    warnings[i] = tostring(message.message or message.type or message):gsub('%s+', ' ')
  end
  local text, notes = ok and result or tostring(result), table.concat(warnings, '\n')
  io.write(string.format('%s %d %d\n', ok and 'ok' or 'error', #text, #notes), text, notes)
  io.flush()
end

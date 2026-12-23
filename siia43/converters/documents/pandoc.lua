-- Sistema il documento prima che Pandoc lo scriva in Markdown.

-- Il titolo (stile "Title") finisce nei metadati e con gfm sparirebbe: lo rimettiamo come
-- titolo di livello 1 e abbassiamo di un livello gli altri.
function Pandoc(doc)
  local front = pandoc.List()
  local meta = doc.meta
  local function add(value, make)
    if value == nil then return end
    local kind = pandoc.utils.type(value)
    if kind == 'List' then
      for _, v in ipairs(value) do add(v, make) end
    elseif kind == 'Blocks' then
      front:extend(value)
    elseif pandoc.utils.stringify(value) ~= '' then
      front:insert(make(kind == 'Inlines' and value or pandoc.Inlines(pandoc.utils.stringify(value))))
    end
  end
  if meta.title and pandoc.utils.stringify(meta.title) ~= '' then
    doc = doc:walk { Header = function(h) h.level = math.min(h.level + 1, 6); return h end }
    add(meta.title, function(x) return pandoc.Header(1, x) end)
  end
  for _, key in ipairs { 'subtitle', 'author', 'date' } do add(meta[key], pandoc.Para) end
  if meta.abstract then add(meta.abstract, pandoc.Para) end
  front:extend(doc.blocks)
  return pandoc.Pandoc(front)
end

-- Un segnaposto con il percorso dell'immagine nel pacchetto e il testo alternativo: i byte li legge
-- l'adattatore dal file originale (pandoc_adapter._pictures).
function Image(img)
  local alt = pandoc.utils.stringify(img.caption):gsub('%-%-+', '-'):gsub('%s+', ' ')
  local src = img.src:gsub('%s', '%%20'):gsub('%-%-+', '-')
  return pandoc.RawInline('html', '<!-- siia43-src:' .. src .. ' alt:' .. alt .. ' -->')
end

-- Rumore tipico di Word: segnalibri, sottolineature, rimandi interni del sommario.
function Span(el) return el.content end
function Div(el) return el.content end
function Underline(el) return el.content end
function Link(el)
  if el.target:sub(1, 1) == '#' then return el.content end
  el.attr = pandoc.Attr()
  return el
end

-- Elenchi compatti: se ogni voce è un solo paragrafo (più eventuali sottoelenchi) le righe
-- vuote tra una voce e l'altra non dicono nulla.
local function tighten(list)
  for _, item in ipairs(list.content) do
    for i, block in ipairs(item) do
      local sublist = block.t == 'BulletList' or block.t == 'OrderedList'
      if not (sublist or (i == 1 and (block.t == 'Para' or block.t == 'Plain'))) then return nil end
    end
  end
  for _, item in ipairs(list.content) do
    if item[1] and item[1].t == 'Para' then item[1] = pandoc.Plain(item[1].content) end
  end
  return list
end
BulletList = tighten
OrderedList = tighten

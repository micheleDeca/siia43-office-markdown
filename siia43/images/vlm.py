"""Il modello che legge le immagini: una domanda sola, risposta in JSON vincolata dallo schema."""
import json
import re
from dataclasses import dataclass

PROMPT = """This image was taken from an office document (a Word file or a slide). Decide what it is.

"text": the image is essentially only text: a scanned or photographed page, a screenshot of text, a table, a formula, a slide made of text. Nothing else in it carries meaning.
"picture": anything else: a photo, chart, diagram, drawing, map, logo, screenshot of a program, or a picture that also contains some text.

Then fill "content":
- for "text": transcribe all the text exactly as written, in reading order, as Markdown: "#" only for clear headings, "-" for bullet lists, Markdown tables for tables. Keep the original language. Do not translate, summarize, correct or add anything.
- for "picture": the words visible in the image, in reading order, separated by "; ". Empty if there are none. Do not describe the picture.

Answer only with JSON: {"kind": "text" or "picture", "content": "..."}"""

SCHEMA = {
    "type": "object",
    "properties": {"kind": {"type": "string", "enum": ["text", "picture"]}, "content": {"type": "string"}},
    "required": ["kind", "content"],
    "additionalProperties": False,
}
KINDS = {"text": "testo", "picture": "immagine"}


@dataclass
class Reading:
    kind: str           # "testo" o "immagine"
    text: str
    raw: str


def parse(raw: str) -> Reading:
    """La risposta del modello; solleva ValueError se non è il JSON chiesto."""
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raise ValueError(f"risposta senza JSON: {raw[:200]!r}")
    data = json.loads(match[0])
    kind = KINDS.get(str(data.get("kind", "")).strip().lower())
    if kind is None:
        raise ValueError(f"tipo sconosciuto: {data.get('kind')!r}")
    return Reading(kind, str(data.get("content", "")).strip(), raw)


def salvage(raw: str) -> Reading | None:
    """Una risposta tagliata dal limite di token (di solito il modello si è messo a ripetere).

    La trascrizione a metà non vale come testo: l'immagine resta immagine, e l'inizio del contenuto
    serve solo per il testo alternativo.
    """
    kind = re.search(r'"kind"\s*:\s*"(text|picture)"', raw)
    if not kind:
        return None
    content = re.search(r'"content"\s*:\s*"(.*)', raw, re.S)
    text = content[1] if content else ""
    try:
        text = json.loads(f'"{text[:600].rstrip(chr(92))}"')
    except json.JSONDecodeError:
        text = text.replace("\\n", "\n")
    return Reading("immagine", " ".join(text.split())[:300], raw)


class Model:
    """vLLM in questo processo, su una GPU sola (CUDA_VISIBLE_DEVICES lo decide chi avvia il processo)."""

    def __init__(self, name: str, max_pixels: int = 1280 * 28 * 28, max_tokens: int = 2048,
                 gpu_memory: float = 0.85, max_batch: int = 128):
        from transformers import AutoProcessor
        from vllm import LLM, SamplingParams
        self.name = name
        self._processor = AutoProcessor.from_pretrained(name)
        self._llm = LLM(model=name, gpu_memory_utilization=gpu_memory, max_num_seqs=max_batch,
                        limit_mm_per_prompt={"image": 1}, mm_processor_kwargs={"max_pixels": max_pixels},
                        max_model_len=8192, seed=43)
        try:                                           # vLLM recente
            from vllm.sampling_params import StructuredOutputsParams
            constraint = {"structured_outputs": StructuredOutputsParams(json=SCHEMA)}
        except ImportError:                            # vLLM fino alla 0.10
            from vllm.sampling_params import GuidedDecodingParams
            constraint = {"guided_decoding": GuidedDecodingParams(json=SCHEMA)}
        self._params = SamplingParams(temperature=0.0, max_tokens=max_tokens, repetition_penalty=1.05, **constraint)
        messages = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": PROMPT}]}]
        self._prompt = self._processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)

    def read(self, images: list) -> list[Reading | Exception]:
        """Un gruppo di immagini PIL; per ognuna la lettura, o l'errore se la risposta non si capisce."""
        requests = [{"prompt": self._prompt, "multi_modal_data": {"image": im}} for im in images]
        outputs = self._llm.generate(requests, self._params, use_tqdm=False)
        readings: list[Reading | Exception] = []
        self.tokens = 0
        for out in outputs:
            raw, finish = out.outputs[0].text, out.outputs[0].finish_reason
            self.tokens += len(out.outputs[0].token_ids)
            try:
                readings.append(parse(raw))
            except (ValueError, json.JSONDecodeError) as e:
                cut = salvage(raw) if finish == "length" else None
                readings.append(cut if cut is not None else ValueError(f"{finish}: {e}"))
        return readings

    def close(self) -> None:
        """Ferma il processo del motore: senza, a volte resta vivo e tiene occupata la GPU."""
        import multiprocessing
        try:
            self._llm.llm_engine.engine_core.shutdown()
        except Exception:
            pass
        for child in multiprocessing.active_children():
            child.kill()

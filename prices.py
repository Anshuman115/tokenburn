"""Model prices from LiteLLM's public list, in dollars per million tokens.

prices.json is the copy that ships with tokenburn. A newer copy is downloaded once a day to data/prices.json.
Run this file to update the shipped copy.
"""
import json
import re
import time
import urllib.request

from common import DATA, HERE

URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
SHIPPED, LATEST = HERE / "prices.json", DATA / "prices.json"
FIELDS = {"input": "input_cost_per_token", "output": "output_cost_per_token", "read": "cache_read_input_token_cost",
          "write": "cache_creation_input_token_cost", "write_1h": "cache_creation_input_token_cost_above_1hr"}
# A model name without a seller gets the price of the company that makes it.
MAKERS = ("anthropic", "openai", "gemini", "xai", "deepseek", "dashscope", "moonshot", "zai", "minimax", "mistral",
          "cohere", "meta_llama", "xiaomi_mimo", "volcengine")


def convert(catalog):
    models = {}
    for name, entry in catalog.items():
        if entry.get("mode") not in ("chat", "responses", "completion") or not entry.get("output_cost_per_token"):
            continue
        rates = {k: round(entry[f] * 1e6, 6) for k, f in FIELDS.items() if entry.get(f)}
        over = [int(m[1]) for f in entry if (m := re.fullmatch(r"input_cost_per_token_above_(\d+)k_tokens", f))]
        if over:
            rates["long_over"] = min(over) * 1000
            rates["long"] = {k: round(entry[g] * 1e6, 6) for k, f in FIELDS.items()
                             if entry.get(g := f"{f}_above_{min(over)}k_tokens")}
        models[name] = {"input": 0, **rates}
    for maker in reversed(MAKERS):
        for name in [n for n in models if n.startswith(maker + "/")]:
            short = name.rsplit("/", 1)[-1]
            if short not in catalog:
                models[short] = models[name]
    return dict(sorted(models.items()))


def download():
    with urllib.request.urlopen(URL, timeout=15) as reply:
        return {"source": URL, "fetched": int(time.time()), "models": convert(json.load(reply))}


def load():
    """The newest prices on this machine. A failed download waits for the next day, and the old copy stays in use."""
    if not LATEST.exists() or time.time() - LATEST.stat().st_mtime > 86400:
        try:
            text = json.dumps(download())
        except (OSError, ValueError):
            text = (LATEST if LATEST.exists() else SHIPPED).read_text()
        DATA.mkdir(exist_ok=True)
        tmp = LATEST.with_suffix(".tmp")
        tmp.write_text(text)
        tmp.replace(LATEST)
    return json.loads(LATEST.read_text())["models"]


def find(models, provider, model):
    """The seller's own price, else the maker's price, else nothing. A model sold as free has no price."""
    if model.endswith((":free", "-free")):
        return {}
    short = model.rsplit("/", 1)[-1]
    return models.get(f"{provider}/{model}") or models.get(model) or models.get(short) or {}


def cost(rates, tokens, hour_writes=0):
    if not rates:
        return [0, 0, 0, 0]
    inp, out, read, write = tokens
    if inp + read + write > rates.get("long_over", float("inf")):
        rates = {**rates, **rates["long"]}
    write_rate = rates.get("write", rates["input"])
    return [inp * rates["input"] / 1e6, out * rates["output"] / 1e6, read * rates.get("read", rates["input"]) / 1e6,
            ((write - hour_writes) * write_rate + hour_writes * rates.get("write_1h", write_rate)) / 1e6]


if __name__ == "__main__":
    fresh = download()
    SHIPPED.write_text(json.dumps(fresh, separators=(",", ":")) + "\n")
    print(f"{len(fresh['models']):,} models")

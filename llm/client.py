"""Modele istek atar ve cevabı return eder. Yerel mlx_lm.server da NVIDIA API'si de aynı (OpenAI) biçimi konuşur; her
modelin adresi config.MODELS'ta. Denemek için: python -m llm.client "soru" """

import http.client
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request

import config

api_slots = threading.Semaphore(config.API_PARALLEL)
turn_lock = threading.Lock()
next_turn = 0.0  # sıradaki API isteğinin gidebileceği en erken an (time.monotonic)


def chat(messages, temperature=None, tools=None, model=None):
    """messages: [{"role", "content"}]. model yoksa agent model. Return: text, tool_calls, prompt_tokens,
    completion_tokens, seconds, retries."""
    model = model or config.AGENT_MODEL
    url = config.MODELS[model]
    headers = {"Content-Type": "application/json"}
    key = api_key()
    if key and url.startswith("https://"):  # key yalnızca API'ye gider
        headers["Authorization"] = f"Bearer {key}"
    start = time.monotonic()
    answer = post(url + "/chat/completions", request_body(messages, temperature, tools, model), headers)
    if "error" in answer or not answer.get("choices"):
        raise RuntimeError(f"Model API hatası: {json.dumps(answer)[:500]}")
    message = answer["choices"][0]["message"]
    usage = answer.get("usage") or {}
    return {"text": message.get("content") or "", "tool_calls": message.get("tool_calls") or [],
            "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
            "seconds": round(time.monotonic() - start, 2), "retries": answer.get("retries", 0)}


def request_body(messages, temperature, tools, model):
    body = {"model": model, "messages": messages,
            "temperature": config.TEMPERATURE if temperature is None else temperature,
            "top_p": config.TOP_P, "max_tokens": config.MAX_NEW_TOKENS,
            "chat_template_kwargs": {"enable_thinking": False}}
    if tools:
        body["tools"] = tools
    return body


def post(url, body, headers):
    """İsteği gönderir. Geçici hatada (408, 429, 5xx, kopan bağlantı) bekleyip yeniden dener: 5, 10, 20, ... sn,
    LLM_RETRIES kez. Key yanlışsa ya da kredi bittiyse (401, 402) koşu durur: her soru etkilenir."""
    for attempt in range(config.LLM_RETRIES):
        last = attempt == config.LLM_RETRIES - 1
        try:
            answer = send(urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers), url)
            answer["retries"] = attempt
            if not is_temporary((answer.get("error") or {}).get("code")) or last:  # hata bazen 200 cevabının içinde
                return answer
        except urllib.error.HTTPError as error:
            if error.code in (401, 402):
                raise SystemExit(f"Model API hatası {error.code}: API key'i ve krediyi kontrol et.") from error
            if not is_temporary(error.code) or last:
                raise RuntimeError(f"Model API hatası {error.code}: {error.read().decode(errors='replace')[:500]}") \
                    from error
        except (OSError, http.client.HTTPException, ValueError) as error:  # bağlantı koptu, zaman aşımı, JSON değil
            if last:
                raise RuntimeError(f"Modele ulaşılamadı ({url}): {error}") from error
        time.sleep(5 * 2 ** attempt)


def is_temporary(code):
    return isinstance(code, int) and (code in (408, 429) or code >= 500)


def send(request, url):
    """API'ye (https) aynı anda en fazla API_PARALLEL istek gider, aralarında en az API_MIN_INTERVAL_SECONDS."""
    if not url.startswith("https://"):
        return read_answer(request)
    with api_slots:
        wait_for_turn()
        return read_answer(request)


def wait_for_turn():
    """API istekleri sırayla gider, aralarında en az API_MIN_INTERVAL_SECONDS (dakikadaki istek sınırı)."""
    global next_turn
    with turn_lock:
        wait = next_turn - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        next_turn = time.monotonic() + config.API_MIN_INTERVAL_SECONDS


def read_answer(request):
    """Cevap parça parça okunur; toplam süre LLM_TIMEOUT_SECONDS'ı geçerse TimeoutError. Sağlayıcı bağlantıyı ara ara
    boşluk göndererek açık tutup hiç cevap vermeyebilir; socket zaman aşımı tek başına bunu kesmez."""
    deadline = time.monotonic() + config.LLM_TIMEOUT_SECONDS
    data = b""
    with urllib.request.urlopen(request, timeout=config.LLM_TIMEOUT_SECONDS) as response:
        while chunk := response.read1(65536):
            if time.monotonic() > deadline:
                raise TimeoutError(f"no complete answer in {config.LLM_TIMEOUT_SECONDS} seconds")
            data += chunk
    return json.loads(data)


def api_key():
    """API key: önce environment variable, yoksa proje kökündeki .env dosyası."""
    name = config.LLM_API_KEY_NAME
    if os.environ.get(name):
        return os.environ[name]
    env_file = config.PROJECT_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            key, _, value = line.partition("=")
            if key.strip().removeprefix("export ").strip() == name:
                return value.strip().strip("\"'")
    return None


if __name__ == "__main__":
    reply = chat([{"role": "user", "content": sys.argv[1]}])
    print(reply["text"])
    print(f"\n[{config.AGENT_MODEL}: {reply['prompt_tokens']} prompt token, {reply['completion_tokens']} cevap token, "
          f"{reply['seconds']} sn]")

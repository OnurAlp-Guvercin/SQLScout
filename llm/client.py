"""Modele istek atar ve cevabı return eder. Yerel mlx_lm.server da NVIDIA API'si de aynı (OpenAI) biçimi konuşur.
Denemek için: python llm/client.py ["soru"] (agent model'e gider)"""

import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request

import config

LLM_API_KEY_NAME = "NVIDIA_API_KEY"  # key .env dosyasında durur; yalnızca https adreslerine gönderilir
TEMPERATURE = 0  # agent model ve evaluation model her adımda en olası cevabı seçer
TOP_P = 0.8
MAX_NEW_TOKENS = 1024
LLM_TIMEOUT_SECONDS = 300  # bir isteğin toplam süresi; geçerse kesilip yeniden denenir
LLM_RETRIES = 9  # geçici hatada bekleme 2, 4, 8, ... 256 sn (toplam ~8.5 dk)
RETRY_FIRST_WAIT_SECONDS = 2  # 429'ların çoğu tek bir kısa beklemeyle geçiyor

last_api_request = 0.0  # API'ye son isteğin gönderildiği an (time.monotonic)


def chat(messages, model=None, url=None, temperature=None, tools=None):
    """messages: [{"role", "content"}]. model ve url verilmezse agent model. Return: text, tool_calls,
    prompt_tokens, completion_tokens, seconds, retries."""
    model = model or config.AGENT_MODEL
    url = url or config.AGENT_MODEL_URL
    headers = {"Content-Type": "application/json"}
    key = api_key()
    if url.startswith("https://"):  # key ve istekler arası bekleme yalnızca API'de
        wait_for_api()
        if key:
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


def wait_for_api():
    """API'ye son istekten bu yana config.API_REQUEST_GAP_SECONDS geçmediyse kalanı bekler."""
    global last_api_request
    wait = last_api_request + config.API_REQUEST_GAP_SECONDS - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    last_api_request = time.monotonic()


def request_body(messages, temperature, tools, model):
    body = {"model": model, "messages": messages,
            "temperature": TEMPERATURE if temperature is None else temperature,
            "top_p": TOP_P, "max_tokens": MAX_NEW_TOKENS,
            "chat_template_kwargs": {"enable_thinking": False}}
    if tools:
        body["tools"] = tools
    return body


def post(url, body, headers):
    """İsteği gönderir. Geçici hatada (408, 429, 5xx, API'de kopan bağlantı) bekleyip yeniden dener: 2, 4, 8, ...
    sn, LLM_RETRIES kez. Yerel sunucuya bağlanılamazsa hemen hata verir (sunucu kapalı). Key yanlışsa ya da kredi
    bittiyse (401, 402) koşu durur: her soru etkilenir."""
    for attempt in range(LLM_RETRIES):
        last = attempt == LLM_RETRIES - 1
        try:
            answer = read_answer(urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers))
            answer["retries"] = attempt
            if not is_temporary((answer.get("error") or {}).get("code")) or last:  # hata bazen 200 cevabının içinde
                return answer
        except urllib.error.HTTPError as error:
            if error.code in (401, 402):
                raise SystemExit(f"Model API hatası {error.code}: API key'i ve krediyi kontrol et.") from error
            if not is_temporary(error.code) or last:
                raise RuntimeError(f"Model API hatası {error.code}: {error.read().decode(errors='replace')[:500]}") \
                    from error
        except (OSError, http.client.HTTPException, ValueError) as error:  # bağlantı yok ya da koptu, zaman aşımı
            if last or not url.startswith("https://"):
                raise RuntimeError(f"Modele ulaşılamadı ({url}): {error}") from error
        time.sleep(RETRY_FIRST_WAIT_SECONDS * 2 ** attempt)


def is_temporary(code):
    return isinstance(code, int) and (code in (408, 429) or code >= 500)


def read_answer(request):
    """Cevap parça parça okunur; toplam süre LLM_TIMEOUT_SECONDS'ı geçerse TimeoutError. Sağlayıcı bağlantıyı ara ara
    boşluk göndererek açık tutup hiç cevap vermeyebilir; socket zaman aşımı tek başına bunu kesmez."""
    deadline = time.monotonic() + LLM_TIMEOUT_SECONDS
    data = b""
    with urllib.request.urlopen(request, timeout=LLM_TIMEOUT_SECONDS) as response:
        while chunk := response.read1(65536):
            if time.monotonic() > deadline:
                raise TimeoutError(f"no complete answer in {LLM_TIMEOUT_SECONDS} seconds")
            data += chunk
    return json.loads(data)


def api_key():
    """API key: önce environment variable, yoksa proje kökündeki .env dosyası."""
    name = LLM_API_KEY_NAME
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
    reply = chat([{"role": "user", "content": sys.argv[1] if len(sys.argv) > 1 else "Reply with exactly one word: OK"}])
    print(reply["text"])
    print(f"\n[{config.AGENT_MODEL}: {reply['prompt_tokens']} prompt token, {reply['completion_tokens']} cevap token, "
          f"{reply['seconds']} sn]")

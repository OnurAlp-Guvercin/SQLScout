"""llm/client.py testleri. API'ye gerçek request atan test, API key yoksa atlanır."""

import io
import time
import urllib.error
import urllib.request

import pytest

import config
from llm import client


def test_request_body_uses_config_and_disables_thinking():
    body = client.request_body([{"role": "user", "content": "hi"}], None, None, config.AGENT_MODEL)
    assert body["model"] == config.AGENT_MODEL
    assert body["temperature"] == client.TEMPERATURE
    assert body["top_p"] == client.TOP_P
    assert body["max_tokens"] == client.MAX_NEW_TOKENS
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert "tools" not in body
    assert client.request_body([], None, None, config.EVALUATION_MODEL)["model"] == config.EVALUATION_MODEL


def test_each_model_goes_to_its_own_address_and_only_the_api_gets_the_key(monkeypatch):
    monkeypatch.setattr(config, "AGENT_MODEL_URL", "http://127.0.0.1:8080/v1")
    monkeypatch.setattr(client, "api_key", lambda: "secret")
    sent = []

    def post(url, body, headers):
        sent.append((url, body["model"], headers.get("Authorization")))
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(client, "post", post)
    client.chat([], "judge", "https://api.example/v1")
    client.chat([])  # model verilmezse agent model
    assert sent == [("https://api.example/v1/chat/completions", "judge", "Bearer secret"),
                    ("http://127.0.0.1:8080/v1/chat/completions", config.AGENT_MODEL, None)]


def test_api_requests_are_spaced_but_local_ones_are_not(monkeypatch):
    clock = [100.0]
    waits = []
    monkeypatch.setattr(time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(time, "sleep", lambda seconds: waits.append(seconds))
    monkeypatch.setattr(client, "last_api_request", 0.0)
    monkeypatch.setattr(config, "API_REQUEST_GAP_SECONDS", 2)
    monkeypatch.setattr(client, "post", lambda url, body, headers: {"choices": [{"message": {"content": "ok"}}]})
    client.chat([], "judge", "https://api.example/v1")  # ilk API isteği: beklemez
    clock[0] += 0.5
    client.chat([], "judge", "https://api.example/v1")  # 0.5 sn sonra: 1.5 sn bekler
    client.chat([], "agent", "http://127.0.0.1:8080/v1")  # yerel sunucu: beklemez
    assert waits == [1.5]


def test_request_body_passes_given_values():
    tools = [{"type": "function", "function": {"name": "submit"}}]
    body = client.request_body([], 0.0, tools, config.AGENT_MODEL)
    assert body["temperature"] == 0.0
    assert body["tools"] == tools


def test_api_key_is_read_from_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv(client.LLM_API_KEY_NAME, raising=False)
    monkeypatch.setattr(config, "PROJECT_DIR", tmp_path)
    assert client.api_key() is None
    (tmp_path / ".env").write_text(f'OTHER=1\nexport {client.LLM_API_KEY_NAME}="secret-123"\n')
    assert client.api_key() == "secret-123"
    monkeypatch.setenv(client.LLM_API_KEY_NAME, "from-environment")
    assert client.api_key() == "from-environment"


def test_dropped_connection_is_retried(monkeypatch):
    attempts = []

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        attempts.append(1)
        if len(attempts) == 1:
            raise ConnectionResetError("bağlantı koptu")
        return Response(b'{"choices": []}')

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(time, "sleep", lambda seconds: None)
    assert client.post("https://test", {}, {}) == {"choices": [], "retries": 1}  # API'de bir kez yeniden denendi
    assert len(attempts) == 2


def test_a_closed_local_server_fails_at_once(monkeypatch):
    """Yerel sunucuya bağlanılamıyorsa beklenmez: sunucu kapalıdır."""
    def fake_urlopen(request, timeout):
        raise ConnectionRefusedError("bağlantı reddedildi")

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(time, "sleep", lambda seconds: pytest.fail("yerel sunucu için beklenmemeli"))
    with pytest.raises(RuntimeError, match="Modele ulaşılamadı"):
        client.post("http://127.0.0.1:8080/v1/chat/completions", {}, {})


def test_an_answer_that_never_finishes_is_cut_and_retried(monkeypatch):
    """Sağlayıcı bağlantıyı ara ara boşluk göndererek açık tutar ama cevabı hiç bitirmez: toplam süre sınırı keser."""
    class Endless:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read1(self, size):
            time.sleep(0.01)
            return b" "

    monkeypatch.setattr(urllib.request, "urlopen", lambda request, timeout: Endless())
    monkeypatch.setattr(client, "LLM_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(client, "LLM_RETRIES", 1)
    with pytest.raises(RuntimeError, match="no complete answer"):
        client.post("https://test", {}, {})


def test_wrong_key_stops_the_run(monkeypatch):
    """401/402: her soru aynı hatayı alır; cevaplar kontrolsüz kabul edilmesin diye koşu durur."""
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError("http://test", 401, "Unauthorized", {}, io.BytesIO(b"no auth"))

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(SystemExit):
        client.post("http://test", {}, {})


@pytest.mark.skipif(client.api_key() is None, reason="API key yok (.env'de NVIDIA_API_KEY)")
def test_api_answers():
    reply = client.chat([{"role": "user", "content": "Reply with exactly one word: OK"}], config.EVALUATION_MODEL,
                        config.EVALUATION_MODEL_URL, temperature=0.0)
    assert reply["text"].strip()
    assert reply["completion_tokens"] > 0

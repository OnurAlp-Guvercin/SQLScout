"""Bir sorunun çözümü boyunca tutulan durum (Context): konuşma, cache, sayaçlar, evaluation model'in kararları.
Agent loop (harness/agent.py) ve tool'lar (harness/tools/) bunu okur ve günceller."""

from dataclasses import dataclass, field


@dataclass
class Context:
    """Bir sorunun çözümü boyunca tutulan durum."""
    question: str
    evidence: str
    db_path: str
    messages: list = field(default_factory=list)  # agent model'in gördüğü konuşma
    steps: list = field(default_factory=list)  # her tool call ve sonucu (sonuç dosyasına)
    calls: int = 0  # yapılan tool call sayısı
    cache: dict = field(default_factory=dict)  # execute_sql.sql_key(sql) → gerçek sonuç
    stuck: bool = False  # son çağrı reddedildi ya da tekrardı: sıradaki adım örneklenir
    final_check_fails: int = 0
    submitted_sql: str = None  # submit edilen ve hatasız çalışan son SQL: fallback answer
    stop_reason: str = None  # agent neden cevap kabul edilmeden durdu
    evaluations: list = field(default_factory=list)  # evaluation model'in kararları: {"sql", "approved", "reason"}
    evaluation_error: str = None  # evaluation model'e ulaşılamadıysa
    show_step: object = None  # verilirse her adım olduğu anda yazdırılır (run.py)
    stats: dict = field(default_factory=lambda: {"executions": 0, "prompt_tokens": 0, "completion_tokens": 0,
                                                 "retries": 0})

    def add(self, step, result):
        """Tool call'u ve sonucunu (observation) konuşmaya ve adımlara ekler."""
        if step["id"]:
            call = {"id": step["id"], "type": "function",
                    "function": {"name": step["tool"], "arguments": step["arguments"]}}
            self.messages.append({"role": "assistant", "content": step["text"], "tool_calls": [call]})
            self.messages.append({"role": "tool", "tool_call_id": step["id"], "content": result})
        else:
            self.messages.append({"role": "assistant", "content": step["text"]})
            self.messages.append({"role": "user", "content": result})
        self.steps.append({"tool": step["tool"], "args": step["args"], "text": step["text"], "result": result})
        if self.show_step:
            self.show_step(len(self.steps), self.steps[-1])

    def count_usage(self, reply):
        """Bir model isteğinin token'larını ve yeniden deneme sayısını sayaçlara ekler."""
        for name in ("prompt_tokens", "completion_tokens", "retries"):
            self.stats[name] += reply.get(name) or 0

    def answer(self, sql, label, error_message=None):
        """Sorunun sonucu: cevap, label ve sonuç dosyasına yazılacak her şey; messages: agent model'in gördüğü
        konuşmanın tamamı (experience log, eğitim verisi)."""
        return {"sql": sql, "label": label, "error_message": error_message, "tool_calls": self.calls, **self.stats,
                "stop_reason": self.stop_reason, "evaluations": self.evaluations,
                "evaluation_error": self.evaluation_error, "steps": self.steps, "messages": self.messages}

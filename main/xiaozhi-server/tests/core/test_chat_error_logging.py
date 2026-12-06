"""Exercise chat() without starting the server or importing live providers."""
import ast
import logging
from pathlib import Path
from types import SimpleNamespace
import unittest
import uuid

SOURCE = Path(__file__).resolve().parents[2] / "core" / "connection.py"
TURN = "Frase artificial de controle."
DETAIL = "Detalhe artificial do provedor."
FALLBACK = "Resposta de contingência da fixture."


def item(**fields):
    return SimpleNamespace(**fields)


def load_chat():
    # Load the actual method without the module-level audio/provider imports.
    source = SOURCE.read_text(encoding="utf-8")
    handler = next(node for node in ast.parse(source).body
                   if isinstance(node, ast.ClassDef) and node.name == "ConnectionHandler")
    method = next(node for node in handler.body
                  if isinstance(node, ast.FunctionDef) and node.name == "chat")
    namespace = {
        "uuid": uuid, "TAG": "core.connection", "Message": item, "TTSMessageDTO": item,
        "SentenceType": item(FIRST="FIRST", MIDDLE="MIDDLE", LAST="LAST"),
        "ContentType": item(ACTION="ACTION", TEXT="TEXT"),
        "get_system_error_response": lambda config: FALLBACK,
    }
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(SOURCE), "exec"), namespace)
    return namespace["chat"]


class Capture:
    """Capture formatted messages and keyword fields at the WARNING threshold."""

    def __init__(self):
        self.records = []

    def bind(self, **fields):
        return self

    def emit(self, level, message, fields):
        if level >= logging.WARNING:
            self.records.append((logging.getLevelName(level), message.format(**fields), fields))

    def info(self, message, **fields):
        self.emit(logging.INFO, message, fields)

    def error(self, message, **fields):
        self.emit(logging.ERROR, message, fields)


def fail_before_iteration(*args):
    raise RuntimeError(DETAIL)


def fail_during_iteration(*args):
    yield ""
    raise RuntimeError(DETAIL)


class ChatErrorLoggingTest(unittest.TestCase):
    def check_failure(self, stage, code, response, frames):
        capture = Capture()
        queue = []
        dialogue = []
        connection = item(
            logger=capture,
            dialogue=item(put=dialogue.append,
                          get_llm_dialogue_with_memory=lambda *args: dialogue),
            tts=item(tts_text_queue=item(put=queue.append)),
            intent_type="none", memory=None, current_speaker=None,
            llm=item(response=response), session_id=uuid.uuid4().hex, config={},
            client_abort=False,
        )

        self.assertIsNone(load_chat()(connection, TURN))
        self.assertEqual([(message.role, message.content) for message in dialogue],
                         [("user", TURN)])
        self.assertEqual([(frame.sentence_type, frame.content_type) for frame in queue],
                         frames)
        self.assertTrue(all(frame.sentence_id == connection.sentence_id for frame in queue))
        if stage == "stream":
            self.assertEqual(queue[1].content_detail, FALLBACK)

        self.assertEqual(len(capture.records), 1)
        level, message, fields = capture.records[0]
        self.assertEqual(level, "ERROR")
        self.assertFalse(TURN in message or DETAIL in message, "Free text reached the log")
        self.assertNotIn(connection.session_id, message)
        self.assertRegex(connection.sentence_id, r"^[0-9a-f]{32}$")
        self.assertEqual(fields, {"turn_id": connection.sentence_id})
        self.assertEqual(message, f"LLM chat failed stage={stage} code={code} "
                                  f"turn_id={connection.sentence_id}")

    def test_request_preparation_failure_preserves_early_return(self):
        self.check_failure("prepare", "LLM_PREPARE_FAILED", fail_before_iteration,
                           [("FIRST", "ACTION")])

    def test_stream_failure_preserves_fallback_and_end_frame(self):
        self.check_failure("stream", "LLM_STREAM_FAILED", fail_during_iteration,
                           [("FIRST", "ACTION"), ("MIDDLE", "TEXT"), ("LAST", "ACTION")])


if __name__ == "__main__":
    unittest.main()

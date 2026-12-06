import itertools

import pytest
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage

from app.db import Database
from scripts.seed_db import seed


class ScriptedToolModel(FakeMessagesListChatModel):
    """Fake chat model that replays scripted AIMessages and accepts bind_tools()."""

    def bind_tools(self, tools, **kwargs):
        return self


_ids = itertools.count()


def tool_call(name: str, **args) -> AIMessage:
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{next(_ids)}"}])


@pytest.fixture(scope="session")
def db_path(tmp_path_factory):
    return seed(tmp_path_factory.mktemp("data") / "shop.db")


@pytest.fixture
def db(db_path):
    return Database(db_path, max_rows=50)

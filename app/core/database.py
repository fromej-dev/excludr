from typing import Annotated

from fastapi import Depends
from sqlmodel import create_engine, Session

from app.core.config import get_settings

settings = get_settings()


database_url = settings.database_url

connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
engine = create_engine(database_url, connect_args=connect_args)


def get_session():
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]

from app.features.users.models import *  # noqa: F403, E402
from app.features.auth.models import *  # noqa: F403, E402
from app.features.projects.models import *  # noqa: F403, E402
from app.features.research.models import *  # noqa: F403, E402
from app.features.criteria.models import *  # noqa: F403, E402
from app.features.screening.models import *  # noqa: F403, E402
from app.features.audit.models import *  # noqa: F403, E402
from app.features.billing.models import *  # noqa: F403, E402
from app.features.ai_usage.models import *  # noqa: F403, E402

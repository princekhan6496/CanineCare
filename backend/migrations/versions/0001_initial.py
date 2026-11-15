"""Initial complete CanineCare schema."""
from alembic import op
from app.db import Base
import app.models  # noqa: F401
revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(bind=op.get_bind(), checkfirst=True)

def downgrade():
    # Clinical data is intentionally preserved; destructive downgrade is disabled.
    pass

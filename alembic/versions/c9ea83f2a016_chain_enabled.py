"""Keep existing chains active when adding the playback switch."""
from alembic import op
import sqlalchemy as sa

revision = "c9ea83f2a016"
down_revision = "51f4f443b696"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("chains", sa.Column(
        "enabled", sa.Boolean(), nullable=False, server_default=sa.true()
    ))


def downgrade():
    op.drop_column("chains", "enabled")

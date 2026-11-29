"""What a production host imports: the application, built from its settings.

Locally, use `uv run python -m app.serve` instead.
"""

from app.config import load_settings
from app.main import create_app

app = create_app(load_settings())

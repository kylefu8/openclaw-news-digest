#!/bin/bash
# openclaw-news-digest setup script
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

echo "=== openclaw-news-digest setup ==="

# Create virtual environment
if [ ! -d ".venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv .venv
fi

echo "Installing dependencies..."
.venv/bin/pip install -q -e ".[dev]"

# Create data directory
mkdir -p data

# Install pre-commit hooks (if git repo)
if [ -d ".git" ] && command -v .venv/bin/pre-commit &>/dev/null; then
    echo "Installing pre-commit hooks..."
    .venv/bin/pre-commit install
fi

echo ""
echo "✅ Setup complete!"
echo ""
echo "Quick test:"
echo "  source .venv/bin/activate"
echo "  python collect.py --flow fast --max-items 5 --format text"
echo ""
echo "Run tests:"
echo "  .venv/bin/pytest -v"
echo ""
echo "To set up OpenClaw cron jobs, see README.md or just ask your OpenClaw assistant:"
echo '  "帮我用 cron_templates/ 创建两个定时推送 cron job"'

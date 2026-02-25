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
.venv/bin/pip install -q -r requirements.txt

# Create data directory
mkdir -p data

echo ""
echo "✅ Setup complete!"
echo ""
echo "Quick test:"
echo "  source .venv/bin/activate"
echo "  python collect.py --flow fast --max-items 5 --format text"
echo ""
echo "To set up OpenClaw cron jobs, edit cron_templates/*.json:"
echo "  - Replace {{WORKSPACE}} with your workspace path"
echo "  - Replace {{CHANNEL}} with your channel (feishu/telegram/discord/...)"
echo "  - Replace {{TARGET}} with your target (user:xxx or chat:xxx)"
echo "  - Then import via OpenClaw /cron command or API"

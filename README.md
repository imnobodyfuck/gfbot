# Rachel-style Telegram bot
1. Put your export folder somewhere, then:
   python3 scripts/parse_export.py "<ChatExport dir>" data/messages.jsonl
   python3 scripts/build_dataset.py data/messages.jsonl data/ --her rachel
2. pip install -r requirements.txt ; copy .env.example to .env and fill it in
3. export $(grep -v '^#' .env | cut -d' ' -f1 | xargs) && python3 bot/bot.py

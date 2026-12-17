"""نقطه ورود اجرای بات بله (polling) — کافی است BALE_BOT_TOKEN در .env باشد.

    python run_bale_bot.py
"""

import sys

from app.bale.polling import main

if __name__ == "__main__":
    sys.exit(main())

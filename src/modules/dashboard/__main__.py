"""Launch Streamlit with the BookScope dashboard entry point."""

from pathlib import Path
import sys

from streamlit.web import cli


def main() -> int:
    app = Path(__file__).with_name("app.py")
    sys.argv[1:1] = ["run", str(app), "--server.address=127.0.0.1",
                     "--browser.gatherUsageStats=false", "--theme.base=light",
                     "--theme.primaryColor=#16736a", "--theme.secondaryBackgroundColor=#edf4f0"]
    return cli.main()


if __name__ == "__main__":
    raise SystemExit(main())

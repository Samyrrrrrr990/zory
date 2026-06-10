"""One-time Gmail OAuth. Produces token.json used by monitor.py.

Prereq: a Google Cloud OAuth *Desktop app* client downloaded as credentials.json
in this folder (Gmail API enabled on the project)."""
import os
from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly",
          "https://www.googleapis.com/auth/gmail.send"]


def main():
    if not os.path.exists("credentials.json"):
        print("[auth_gmail] ERROR: credentials.json not found.")
        print("  1. console.cloud.google.com -> create/select a project")
        print("  2. Enable the Gmail API")
        print("  3. APIs & Services -> Credentials -> Create OAuth client ID")
        print("     -> Application type: Desktop app")
        print("  4. Download the JSON, save it here as credentials.json")
        return
    flow = InstalledAppFlow.from_client_secrets_file("credentials.json", SCOPES)
    creds = flow.run_local_server(port=0)
    with open("token.json", "w", encoding="utf-8") as f:
        f.write(creds.to_json())
    print("[auth_gmail] Success. token.json written. You can run main.py now.")


if __name__ == "__main__":
    main()

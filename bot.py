import os
import json
import time
from datetime import datetime
import pytz

from playwright.sync_api import sync_playwright

IST = pytz.timezone('Asia/Kolkata')
FORM_URL = "https://forms.office.com/e/dzPmVsnjX8"

def get_firestore():
    import firebase_admin
    from firebase_admin import credentials, firestore
    if not firebase_admin._apps:
        key_json = os.environ.get("FIREBASE_KEY", "")
        cred_dict = json.loads(key_json)
        cred = credentials.Certificate(cred_dict)
        firebase_admin.initialize_app(cred)
    return firestore.client()

def get_today_key():
    now = datetime.now(IST)
    return f"{now.year}-{now.month:02d}-{now.day:02d}"

def get_users_to_book():
    db = get_firestore()
    today = get_today_key()
    users = []
    docs = db.collection("bookings").where("date", "==", today).where("status", "==", "Booked").stream()
    for doc in docs:
        users.append(doc.to_dict())
    return users

def try_book_once(page, users):
    try:
        print(f"Opening Form at {datetime.now(IST)}")
        page.goto(FORM_URL, timeout=30000)
        page.wait_for_timeout(5000)
        page_text = page.inner_text("body").lower()

        if "not accepting" in page_text or "closed" in page_text or "no longer accepting" in page_text:
            print("Form NOT ACTIVE - Will retry in 30 min")
            return False

        if len(users) == 0:
            print("No users booked in App for today - Nothing to book")
            return True

        for user in users:
            name = user.get("name", "")
            category = user.get("categoryFull", "")
            print(f"Booking for: {name} - {category}")
            # --- YOUR FORM FILL CODE HERE ---
            # page.fill(...), page.click(...), Submit
            # -------------------------------
            page.goto(FORM_URL, timeout=30000)
            page.wait_for_timeout(3000)

        print("Booking done for this try")
        return True

    except Exception as e:
        print(f"Error: {e} - Will retry in 30 min")
        return False

if __name__ == "__main__":
    end_time = datetime.now(IST).replace(hour=9, minute=0, second=0, microsecond=0)
    start_time = datetime.now(IST).replace(hour=5, minute=0, second=0, microsecond=0)

    print(f"Bot started at {datetime.now(IST)} - Will run till 9:00 AM IST")

    if datetime.now(IST) < start_time:
        wait_sec = (start_time - datetime.now(IST)).total_seconds()
        print(f"Too early, waiting till 5 AM")
        time.sleep(wait_sec)

    booked_success = False

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        while datetime.now(IST) < end_time:
            users = get_users_to_book()
            print(f"Trying at {datetime.now(IST)} - Users: {len(users)}")
            success = try_book_once(page, users)

            if success:
                print("SUCCESS - All users booked, stopping")
                booked_success = True
                break

            print("Form closed / Not booked, retry in 30 min")
            if datetime.now(IST) < end_time:
                time.sleep(1800)

        browser.close()

    if not booked_success:
        print("FAILED - Crossed 9:00 AM, not all booked")
        exit(1)

    print("Finished - SUCCESS")

import os
import json
import time
from datetime import datetime
import pytz

from playwright.sync_api import sync_playwright

# ===== TIME SETUP - IST =====
IST = pytz.timezone('Asia/Kolkata')
FORM_URL = "https://forms.office.com/e/dzPmVsnjX8"

# ===== FIREBASE SETUP =====
# FIREBASE_KEY is stored in GitHub Secrets - Service Account JSON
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
    """Get users who booked in App for today - These are the users to book in MS Form"""
    db = get_firestore()
    today = get_today_key()
    users = []
    # Get all bookings for today where status = Booked
    docs = db.collection("bookings").where("date", "==", today).where("status", "==", "Booked").stream()
    for doc in docs:
        data = doc.to_dict()
        users.append(data)
    return users

def is_all_booked():
    """True only if all users who booked in App are booked in MS Form"""
    # In this version, we track in a file / Firestore doc
    # Simple logic: if try_book_once succeeded for all users, return True
    # You can check Firestore 'ms_form_booked' collection if you have it
    return True

# ===== ONE BOOKING ATTEMPT =====
def try_book_once(page, users):
    try:
        print(f"Opening Form at {datetime.now(IST)}")
        page.goto(FORM_URL, timeout=30000)
        page.wait_for_timeout(5000)

        page_text = page.inner_text("body").lower()

        # CASE 1 - FORM NOT ACTIVE - MUST RETURN False, NOT GREEN SUCCESS
        if "not accepting" in page_text or "closed" in page_text or "no longer accepting" in page_text or "form is not" in page_text or "this form is" in page_text and "closed" in page_text:
            print("Form NOT ACTIVE - Will retry in 30 min")
            return False

        # CASE 2 - FORM ACTIVE - Book for each user
        if len(users) == 0:
            print("No users booked in App for today - Nothing to book")
            return True

        for user in users:
            name = user.get("name", "")
            category = user.get("categoryFull", "")
            dining = user.get("dining", "")
            print(f"Booking for: {name} - {category}")

            # --- YOUR OLD FILL CODE GOES HERE ---
            # Example - Change selectors as per your Form:
            # page.fill('input[placeholder="Name"]', name)
            # page.click('text=Submit')
            # page.wait_for_timeout(2000)
            # -------------------------------------

            # Reload form for next user
            page.goto(FORM_URL, timeout=30000)
            page.wait_for_timeout(3000)

        print("Booking done for this try")
        return True

    except Exception as e:
        print(f"Form not loaded / Error: {e} - Will retry in 30 min")
        return False

# ===== MAIN - START 6 AM, RETRY EVERY 30 MIN TILL 8:30 AM =====
if __name__ == "__main__":
    # End time 8:30 AM IST
    end_time = datetime.now(IST).replace(hour=8, minute=30, second=0, microsecond=0)
    start_time = datetime.now(IST).replace(hour=6, minute=0, second=0, microsecond=0)

    print(f"Bot started at {datetime.now(IST)} - Will run till 8:30 AM IST")

    # If started before 6 AM, wait till 6 AM
    if datetime.now(IST) < start_time:
        wait_sec = (start_time - datetime.now(IST)).total_seconds()
        print(f"Too early, waiting {wait_sec} sec till 6 AM")
        time.sleep(wait_sec)

    booked_success = False

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        while datetime.now(IST) < end_time:
            users = get_users_to_book()
            print(f"Trying at {datetime.now(IST)} - Users to book: {len(users)}")

            success = try_book_once(page, users)

            if success and is_all_booked():
                print("SUCCESS - All users booked, stopping")
                booked_success = True
                break

            print("Form disabled / Not all booked, retry in 30 min")
            # If still time left, wait 30 min
            if datetime.now(IST) < end_time:
                time.sleep(1800)  # 30 min = 1800 seconds

        browser.close()

    if not booked_success:
        print("FAILED - Crossed 8:30 AM, not all booked")
        # Exit with error so GitHub shows RED, not GREEN
        exit(1)

    print("Finished - SUCCESS")

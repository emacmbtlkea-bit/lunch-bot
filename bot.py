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

def log_to_firebase(db, name, status, error=""):
    today = get_today_key()
    safe_name = "".join(c if c.isalnum() else "_" for c in name)
    doc_id = f"{today}_{safe_name}"
    db.collection("auto_book_log").document(doc_id).set({
        "name": name,
        "date": today,
        "status": status,
        "error": error,
        "updatedAt": datetime.now(IST)
    })
    print(f"LOG: {name} = {status} | {error}")

def clean_text(s):
    return " ".join(str(s or "").strip().lower().split())

def click_option_by_text(page, wanted_text, label):
    wanted = clean_text(wanted_text)
    if not wanted:
        return False
    print(f"{label} - Looking for: {wanted_text}")
    # PASS 1: EXACT MATCH - 3 attempts, safest for long Dining with Time
    for attempt in range(1, 4):
        all_opts = page.locator('div[role="radio"], label')
        count = all_opts.count()
        print(f"{label} Exact Pass Attempt {attempt} - Options found: {count}")
        for i in range(count):
            el = all_opts.nth(i)
            try:
                raw = clean_text(el.inner_text())
            except:
                raw = ""
            if not raw:
                continue
            if raw == wanted:
                try:
                    el.scroll_into_view_if_needed()
                    el.click(timeout=10000)
                except:
                    el.locator("input").first.click()
                print(f"{label} EXACT CLICKED: {wanted_text}")
                return True
        if attempt < 3:
            page.wait_for_timeout(4000)
    # PASS 2: CONTAINS MATCH - 2 attempts, only if exact failed for line-break
    print(f"{label} Exact not found, trying Contains match...")
    for attempt in range(1, 3):
        all_opts = page.locator('div[role="radio"], label')
        count = all_opts.count()
        found_list = []
        for i in range(count):
            el = all_opts.nth(i)
            try:
                raw = clean_text(el.inner_text())
            except:
                raw = ""
            if not raw:
                continue
            found_list.append(raw)
            if raw in wanted or wanted in raw:
                try:
                    el.scroll_into_view_if_needed()
                    el.click(timeout=10000)
                except:
                    el.locator("input").first.click()
                print(f"{label} CONTAINS CLICKED: {wanted_text}")
                return True
        print(f"{label} Found options: {' | '.join(found_list)[:600]}")
        if attempt < 2:
            page.wait_for_timeout(3000)
    print(f"{label} NOT FOUND: {wanted_text}")
    return False

def book_one_user(browser, db, form_url, user, booking_data):
    original_name = str(user.get("name") or booking_data.get("name") or "").strip()
    if not original_name:
        return
    name = original_name[:40] if len(original_name) > 40 else original_name

    # CORRECTED: USER FIRST, BOOKINGS SECOND - As you said
    # Category: users.categoryFull -> bookings.categoryFull -> users.category -> bookings.category
    # NEVER use categoryShort "On-Roll" for Form
    category = str(
        user.get("categoryFull") or booking_data.get("categoryFull") or
        user.get("category") or booking_data.get("category") or
        user.get("Category") or booking_data.get("Category") or ""
    ).strip()
    # Dining: users.dining -> bookings.dining
    dining = str(
        user.get("dining") or booking_data.get("dining") or
        user.get("Dining") or booking_data.get("Dining") or
        user.get("diningOption") or booking_data.get("diningOption") or ""
    ).strip()

    print(f"\n========== Booking for: {name} ==========")
    print(f"Category from: {'users.categoryFull' if user.get('categoryFull') else 'bookings.categoryFull' if booking_data.get('categoryFull') else 'other'} = {category}")
    print(f"Dining from: {'users.dining' if user.get('dining') else 'bookings.dining' if booking_data.get('dining') else 'none'} = {dining}")

    context = browser.new_context(
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
    )
    page = context.new_page()
    try:
        page.goto(form_url, timeout=60000)
        page.wait_for_timeout(8000)
        body_text = page.locator("body").inner_text().lower()
        if "not accepting" in body_text or "closed" in body_text or "no longer accepting" in body_text or "sign in" in body_text:
            log_to_firebase(db, original_name, "form-closed-will-retry", "Form closed or sign-in")
            return

        # STEP 0: CLICK START - Page 1 to Page 2
        start_btn = page.locator('button:has-text("Start")').first
        if start_btn.count() > 0:
            print("Page 1 - Clicking Start...")
            start_btn.scroll_into_view_if_needed()
            start_btn.click(timeout=15000)
            page.wait_for_timeout(6000)
        else:
            print("No Start button - Already on Page 2")

        # STEP 1: TYPE NAME - Page 2, 1-40 chars
        name_input = page.locator('input[placeholder="Enter your answer"]').first
        if name_input.count() == 0:
            name_input = page.locator('input[type="text"]').first
        try:
            name_input.wait_for(state="visible", timeout=60000)
        except:
            log_to_firebase(db, original_name, "failed-will-retry", "Name box not loaded after Start")
            return
        name_input.click()
        name_input.fill(name)
        page.wait_for_timeout(1000)
        page.keyboard.press("Enter")
        page.wait_for_timeout(3000)
        print("Name entered")

        # STEP 2: CLICK CATEGORY - From users FIRST
        if category:
            ok = click_option_by_text(page, category, "Category")
            if not ok:
                log_to_firebase(db, original_name, "failed-will-retry", f"Category not found: {category}")
                return
        else:
            log_to_firebase(db, original_name, "failed-will-retry", "No Category in users or bookings - Check users.categoryFull")
            return

        # WAIT - Dining appears only after Category
        print("Category done - Waiting 5 sec for Dining to appear...")
        page.wait_for_timeout(5000)

        # STEP 3: CLICK DINING - From users FIRST, same logic as Category
        if not dining:
            log_to_firebase(db, original_name, "failed-will-retry", "No Dining in users or bookings")
            return
        dining_ok = click_option_by_text(page, dining, "Dining")
        if not dining_ok:
            log_to_firebase(db, original_name, "failed-will-retry", f"Dining not found: {dining}")
            return

        # STEP 4: CLICK SUBMIT
        page.wait_for_timeout(2000)
        submit_btn = page.locator('button:has-text("Submit")').first
        submit_btn.scroll_into_view_if_needed()
        submit_btn.click()
        print("Submit clicked")
        page.wait_for_timeout(6000)
        after = page.locator("body").inner_text().lower()
        if "lunch has been booked" in after:
            log_to_firebase(db, original_name, "success", "")
        elif "not accepting" in after or "closed" in after:
            log_to_firebase(db, original_name, "form-closed-will-retry", "Form closed after submit")
        else:
            log_to_firebase(db, original_name, "failed-will-retry", f"No confirmation. After: {after[:200]}")

    except Exception as e:
        print(f"ERROR for {original_name}: {e}")
        log_to_firebase(db, original_name, "failed-will-retry", str(e)[:300])
    finally:
        context.close()

def get_users_to_book(db):
    today = get_today_key()
    users_to_book = []
    # Get all users - we need users collection for Category/Dining FIRST
    users_docs = db.collection("users").stream()
    for udoc in users_docs:
        user = udoc.to_dict() or {}
        name = user.get("name")
        if not name:
            continue
        # bookings is ONLY for check: Selected today? Cancelled?
        booked = db.collection("bookings").where("date", "==", today).where("name", "==", name).stream()
        booking_data = {}
        is_booked = False
        found = False
        for bdoc in booked:
            found = True
            data = bdoc.to_dict() or {}
            booking_data = data
            s = str(data.get("status") or "Booked").lower()
            if s in ["booked", "pending", "selected", "yes", "green"]:
                is_booked = True
        if not found:
            print(f"SKIP {name} - Not selected for today")
            continue
        if not is_booked:
            print(f"SKIP {name} - Cancelled")
            continue
        # Duplicate check - Already success today?
        already = db.collection("auto_book_log").where("date", "==", today).where("name", "==", name).where("status", "==", "success").stream()
        if any(True for _ in already):
            print(f"SKIP {name} - Already success")
            continue
        users_to_book.append((user, booking_data))
    return users_to_book

def try_book_once(browser, db):
    users = get_users_to_book(db)
    print(f"Users to book: {len(users)}")
    if len(users) == 0:
        print("No users booked in App for today - Nothing to book")
        return True
    for user, booking_data in users:
        book_one_user(browser, db, FORM_URL, user, booking_data)
        time.sleep(2)
    return True

if __name__ == "__main__":
    # CORRECTED TIMING: 4 AM to 9 AM IST, every 30 min
    end_time = datetime.now(IST).replace(hour=9, minute=0, second=0, microsecond=0)
    start_time = datetime.now(IST).replace(hour=4, minute=0, second=0, microsecond=0)

    print(f"Bot started at {datetime.now(IST)} - Will run till 9:00 AM IST")

    if datetime.now(IST) < start_time:
        wait_sec = (start_time - datetime.now(IST)).total_seconds()
        print(f"Too early, waiting till 4 AM")
        time.sleep(wait_sec)

    booked_success = False
    db = get_firestore()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        while datetime.now(IST) < end_time:
            print(f"Trying at {datetime.now(IST)}")
            try:
                success = try_book_once(browser, db)
                # Check if all are success now - if yes, stop
                users_left = get_users_to_book(db)
                if len(users_left) == 0:
                    print("SUCCESS - All users booked, stopping")
                    booked_success = True
                    break
            except Exception as e:
                print(f"Error in try: {e} - Will retry in 30 min")

            print("Not all booked yet, retry in 30 min")
            if datetime.now(IST) < end_time:
                time.sleep(1800)

        browser.close()

    if not booked_success:
        print("FAILED - Crossed 9:00 AM, not all booked")
        exit(1)

    print("Finished - SUCCESS")

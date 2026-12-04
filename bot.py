import os, json, time
from datetime import datetime, timedelta
from playwright.sync_api import sync_playwright
import firebase_admin
from firebase_admin import credentials, firestore

key_json = os.environ.get("FIREBASE_KEY")
cred = credentials.Certificate(json.loads(key_json))
firebase_admin.initialize_app(cred)
db = firestore.client()

today_ist = (datetime.utcnow() + timedelta(hours=5, minutes=30)).date()
today_key = today_ist.strftime("%Y-%m-%d")
print(f"Today: {today_key} Day: {today_ist.weekday()} 0=Mon 6=Sun")

if today_ist.weekday() == 6:
    print("Sunday - Skip")
    exit()

doc = db.collection("config").document("form").get()
form_url = doc.to_dict().get("url") if doc.exists else "https://forms.office.com/e/dzPmVsnjX8"
print(f"Form Link from App: {form_url}")

bookings = db.collection("bookings").where("date", "==", today_key).stream()
users = db.collection("users").stream()
user_cat = {u.id: u.to_dict().get("categoryShort", "On-Roll") for u in users}

booked_list = []
for b in bookings:
    d = b.to_dict()
    if d.get("status") == "Booked":
        name = d.get("name")
        cat = user_cat.get(name, "On-Roll")
        if "Trainee" in str(cat) or "Apprentice" in str(cat):
            cat = "Trainee"
        else:
            cat = "On-Roll"
        booked_list.append((name, cat))

print(f"Booked Today: {len(booked_list)} - {booked_list}")
if not booked_list:
    print("No one booked - Exit")
    exit()

def get_form_texts(cat):
    if cat == "Trainee":
        category_text = "Apprentice / NAPS / TPC (Authentic) / Admin based Contract Workmen"
        dining_text = "Ground floor - West Side - Admin Food Court 1 / Time: 12.30 PM to 01.00 PM"
    else:
        category_text = "On Roll / Interns / GET / DET"
        dining_text = "Ground floor - West Side - Admin Food Court 1 / Time: 01.00 PM to 01.30 PM"
    return category_text, dining_text

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page()
    for name, cat in booked_list:
        category_text, dining_text = get_form_texts(cat)
        print(f"--- Booking {name} | {cat} | {dining_text} ---")
        try:
            page.goto(form_url, timeout=60000)
            page.wait_for_timeout(3000)
            start_btn = page.get_by_role("button", name="Start now")
            if start_btn.count() > 0:
                start_btn.first.click()
                page.wait_for_timeout(3000)
            textbox = page.locator('input[type="text"], textarea').first
            textbox.fill(name)
            page.wait_for_timeout(1000)
            page.get_by_text(category_text, exact=False).first.click()
            page.wait_for_timeout(3000)
            page.get_by_text(dining_text, exact=False).first.click()
            page.wait_for_timeout(1000)
            submit_btn = page.get_by_role("button", name="Submit")
            submit_btn.first.click()
            page.wait_for_timeout(3000)
            print(f"Done: {name} Submitted")
            db.collection("auto_book_log").document(f"{today_key}_{name}").set({
                "name": name, "date": today_key, "category": cat,
                "dining": dining_text, "status": "Submitted", "at": firestore.SERVER_TIMESTAMP
            })
        except Exception as e:
            print(f"FAILED {name}: {e}")
            db.collection("auto_book_log").document(f"{today_key}_{name}").set({
                "name": name, "date": today_key, "status": f"Failed: {e}"
            })
    browser.close()
print("All Done")

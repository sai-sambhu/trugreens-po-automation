import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait, Select
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    NoSuchElementException,
    StaleElementReferenceException,
    TimeoutException,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_env(path):
    if not os.path.exists(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_env(os.path.join(ROOT, ".env"))
EMAIL = os.environ.get("POSBYTZ_EMAIL")
PASSWORD = os.environ.get("POSBYTZ_PASSWORD")
if not EMAIL or not PASSWORD:
    raise SystemExit("Add POSBYTZ_EMAIL=... and POSBYTZ_PASSWORD=... to the .env file in the project folder.")

LOGIN_URL = "https://app.posbytz.com/account/login?next=/sale/cash-drawer-shifts/"
PURCHASE_ORDER_URL = "https://app.posbytz.com/inventory/purchase-order/"
PURCHASE_ORDERS_JSON_PATH = os.path.join(ROOT, "purchase_orders.json")
SHIP_TO_SEARCH_TERM = "Trugreens"
CATEGORY_SEARCH_TERM = "Fnv"

EMAIL_XPATH = "/html/body/div[2]/div/div[2]/div/div/div[3]/div/form/div[2]/input"
PASSWORD_XPATH = "/html/body/div[2]/div/div[2]/div/div/div[3]/div/form/div[3]/div/input"
LOGIN_BUTTON_XPATH = "/html/body/div[2]/div/div[2]/div/div/div[3]/div/form/div[5]/button"

NEW_PURCHASE_ORDER_XPATH = "/html/body/div[1]/div[2]/main/form/div/div[2]/a[2]"

# The New Purchase Order form is addressed by stable ids/classes, not by position in the page.
FORM = "//form[@id='js_purchase-order-form']"
SELECT2_SELECTION = "/following-sibling::span[contains(@class, 'select2-container')]//span[contains(@class, 'select2-selection')]"
VENDOR_DROPDOWN_TOGGLE_XPATH = FORM + "//select[contains(@class, 'js_po-vendor-select2')]" + SELECT2_SELECTION
SHIP_TO_DROPDOWN_TOGGLE_XPATH = FORM + "//select[contains(@class, 'js_po-location-select2')]" + SELECT2_SELECTION
SELECT2_SEARCH_INPUT_XPATH = "(//input[contains(@class, 'select2-search__field')])[last()]"
SELECT2_FIRST_RESULT_XPATH = "(//ul[contains(@class, 'select2-results__options')])[last()]/li[contains(@class, 'select2-results__option')][1]"

# Expected delivery date field: gets today's date (IST). Billing date field: gets the date written in the message.
EXPECTED_DATE_INPUT_XPATH = FORM + "//input[contains(@class, 'js_delivery-date')]"
BILLING_DATE_INPUT_XPATH = "/html/body/div[1]/div[2]/main/div[4]/div[2]/div/div/form/div[2]/div[3]/div/div/input[1]"
IST = timezone(timedelta(hours=5, minutes=30))
DATE_PICKER = "(//div[contains(@class, 'daterangepicker') and contains(@style, 'block')])[last()]"
DATE_MONTH_SELECT_XPATH = DATE_PICKER + "//select[contains(@class, 'monthselect')]"
DATE_YEAR_SELECT_XPATH = DATE_PICKER + "//select[contains(@class, 'yearselect')]"
DATE_DAY_CELL_XPATH_TEMPLATE = DATE_PICKER + "//td[contains(@class, 'available') and not(contains(@class, 'off')) and normalize-space(text())='{day}']"
APPLY_DATE_BUTTON_XPATH = DATE_PICKER + "//button[contains(@class, 'applyBtn')]"

CATEGORY_DROPDOWN_TOGGLE_XPATH = FORM + "//select[contains(@class, 'js_po-category-select2')]" + SELECT2_SELECTION
ADD_ITEM_BUTTON_XPATH = FORM + "//button[contains(@class, 'js_item-add')]"

POPUP_COLLAPSE_XPATH = "/html/body/div[3]/div[2]/div/div[2]/span[2]/span[1]/span/span/span"

# "Add Items" tab of the item modal (quick add): pick item, price, qty, Add
ADD_MULTIPLE_ITEMS_TAB_XPATH = "//div[@id='js_item-modal']//a[@href='#quick-add-items']"
QUICK_ADD = "//div[@id='quick-add-items']//form[@id='po-quick-item-select-form']"
ITEM_DROPDOWN_TOGGLE_XPATH = QUICK_ADD + "//select[contains(@class, 'js_select-inventory-item-v2')]" + SELECT2_SELECTION
ITEM_PRICE_INPUT_XPATH = QUICK_ADD + "//input[contains(@class, 'js_item-buying-price')]"
ITEM_QTY_INPUT_XPATH = QUICK_ADD + "//input[@id='js_purchase-qty']"
ITEM_ADD_BUTTON_XPATH = "//button[@id='js_quick-list-add-item']"

DRIVER = None


def save_debug(driver):
    """On failure, keep a screenshot and the page HTML so the broken step can be seen."""
    folder = os.path.join(ROOT, "debug")
    os.makedirs(folder, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    try:
        driver.save_screenshot(os.path.join(folder, f"failure-{stamp}.png"))
        with open(os.path.join(folder, f"failure-{stamp}.html"), "w", encoding="utf-8") as f:
            f.write(driver.page_source)
        print(f"Saved a screenshot and page HTML to {folder}")
    except Exception as e:
        print(f"Could not save debug files: {e}")


def normalize_result_text(text):
    text = re.sub(r"^\d+\s+", "", text.strip())
    return re.sub(r"\s+", "", text)


def click_matching_result(driver, expected_text, timeout=15):
    """Click the dropdown result whose text equals `expected_text` (ignoring spaces, case and a leading number).

    Every result is checked, not just the first, and results are looked up again on each attempt
    because the list re-renders while the search runs (holding one element caused stale clicks).
    """
    wanted = re.sub(r"\s+", "", expected_text).casefold()
    options_xpath = (
        "(//ul[contains(@class, 'select2-results__options')])[last()]"
        "/li[contains(@class, 'select2-results__option')]"
    )
    deadline = time.monotonic() + timeout
    while True:
        try:
            for option in driver.find_elements(By.XPATH, options_xpath):
                text = option.get_attribute("textContent") or ""
                if normalize_result_text(text).casefold() == wanted:
                    safe_click(driver, option)
                    return
        except StaleElementReferenceException:
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError(f"'{expected_text}' did not appear in the dropdown results.")
        time.sleep(0.3)


def safe_click(driver, element, timeout=5):
    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", element)
    deadline = time.monotonic() + timeout
    while True:
        try:
            element.click()
            return
        except ElementClickInterceptedException:
            if time.monotonic() >= deadline:
                driver.execute_script("arguments[0].click();", element)
                return
            time.sleep(0.5)



def pick_date(driver, wait, input_xpath, date, label):
    """Open a date field's calendar and choose `date` (year, month, day), then Apply if the calendar has that button."""
    print(f"Setting {label}: {date.strftime('%Y-%m-%d')}")
    date_input = wait.until(EC.element_to_be_clickable((By.XPATH, input_xpath)))
    safe_click(driver, date_input)

    year_select = wait.until(EC.presence_of_element_located((By.XPATH, DATE_YEAR_SELECT_XPATH)))
    Select(year_select).select_by_value(str(date.year))

    month_select = wait.until(EC.presence_of_element_located((By.XPATH, DATE_MONTH_SELECT_XPATH)))
    Select(month_select).select_by_value(str(date.month - 1))

    time.sleep(0.5)

    day_cell_xpath = DATE_DAY_CELL_XPATH_TEMPLATE.format(day=date.day)
    day_cell = wait.until(EC.element_to_be_clickable((By.XPATH, day_cell_xpath)))
    safe_click(driver, day_cell)

    try:
        apply_button = WebDriverWait(driver, 3).until(EC.element_to_be_clickable((By.XPATH, APPLY_DATE_BUTTON_XPATH)))
        safe_click(driver, apply_button)
    except TimeoutException:
        pass  # some calendars close by themselves after a day is picked
    time.sleep(0.5)

def click_item_result(driver, sku, timeout=20):
    """Click the dropdown result whose SKU equals `sku`.

    The result list re-renders while the search runs, so results are looked up again on every
    attempt instead of holding an element across a re-render (that caused
    StaleElementReferenceException). SKUs are compared as numbers because PosBytz pads them
    inconsistently ("0005", "00029", "202"), and this avoids picking an item that merely contains
    the same digits (searching 0005 also lists SKU 900005).
    """
    def normal(value):
        return value.strip().lstrip("0") or "0"

    options_xpath = (
        "(//ul[contains(@class, 'select2-results__options')])[last()]"
        "/li[contains(@class, 'select2-results__option')]"
    )
    wanted = normal(str(sku))
    deadline = time.monotonic() + timeout
    while True:
        try:
            for option in driver.find_elements(By.XPATH, options_xpath):
                match = re.search(r"SKU\s*:\s*(\S+)", option.get_attribute("textContent") or "")
                if match and normal(match.group(1)) == wanted:
                    safe_click(driver, option)
                    return
        except StaleElementReferenceException:
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError(f"SKU {sku} did not appear in the item search results.")
        time.sleep(0.3)


def open_item_dropdown(driver, wait):
    """Open the item dropdown in the quick-add tab and wait for its search box.

    On a slow computer the tab can still be loading when the dropdown is clicked: the box only gets the blue focus
    outline and the list never opens. So: wait a moment, click, and if no search box shows up try again, then the
    keyboard, then the page's own select2 'open' call.
    """
    select_xpath = QUICK_ADD + "//select[contains(@class, 'js_select-inventory-item-v2')]"
    for attempt in range(1, 5):
        try:
            toggle = wait.until(EC.element_to_be_clickable((By.XPATH, ITEM_DROPDOWN_TOGGLE_XPATH)))
            if attempt == 1:
                time.sleep(1)  # let the tab finish loading
                safe_click(driver, toggle)
            elif attempt == 2:
                safe_click(driver, toggle)
            elif attempt == 3:
                toggle.send_keys(Keys.ARROW_DOWN)  # select2 opens from the keyboard too
            else:
                driver.execute_script("if (window.jQuery) { jQuery(arguments[0]).select2('open'); }",
                                      driver.find_element(By.XPATH, select_xpath))
            WebDriverWait(driver, 6 if attempt == 1 else 4).until(
                EC.visibility_of_element_located((By.XPATH, SELECT2_SEARCH_INPUT_XPATH)))
            return
        except (TimeoutException, StaleElementReferenceException):
            print(f"The item dropdown did not open (attempt {attempt} of 4), trying another way...")
    raise RuntimeError("The item dropdown in the quick-add tab would not open. Check the saved screenshot in the debug folder.")


def main():
    with open(PURCHASE_ORDERS_JSON_PATH) as f:
        data = json.load(f)
    purchase_order = data[0] if isinstance(data, list) else data
    vendor_search_term = purchase_order["vendor"]

    options = Options()
    # options.add_argument("--headless=new")  # uncomment to run without a visible window

    driver = webdriver.Chrome(options=options)
    global DRIVER
    DRIVER = driver
    driver.get(LOGIN_URL)

    wait = WebDriverWait(
        driver,
        15,
        ignored_exceptions=[NoSuchElementException, StaleElementReferenceException],
    )
    email_field = wait.until(EC.presence_of_element_located((By.XPATH, EMAIL_XPATH)))
    email_field.send_keys(EMAIL)

    password_field = driver.find_element(By.XPATH, PASSWORD_XPATH)
    password_field.send_keys(PASSWORD)

    login_button = driver.find_element(By.XPATH, LOGIN_BUTTON_XPATH)
    login_button.click()

    time.sleep(3)

    driver.get(PURCHASE_ORDER_URL)

    time.sleep(5)

    try:
        popup_collapse = WebDriverWait(driver, 8).until(EC.element_to_be_clickable((By.XPATH, POPUP_COLLAPSE_XPATH)))
        safe_click(driver, popup_collapse)
    except Exception:
        pass  # the popup is not always there

    new_po_button = wait.until(EC.element_to_be_clickable((By.XPATH, NEW_PURCHASE_ORDER_XPATH)))
    safe_click(driver, new_po_button)

    vendor_toggle = wait.until(EC.element_to_be_clickable((By.XPATH, VENDOR_DROPDOWN_TOGGLE_XPATH)))
    safe_click(driver, vendor_toggle)

    time.sleep(0.5)

    vendor_search_input = wait.until(EC.visibility_of_element_located((By.XPATH, SELECT2_SEARCH_INPUT_XPATH)))
    vendor_search_input.send_keys(vendor_search_term)

    click_matching_result(driver, vendor_search_term)

    ship_to_toggle = wait.until(EC.element_to_be_clickable((By.XPATH, SHIP_TO_DROPDOWN_TOGGLE_XPATH)))
    safe_click(driver, ship_to_toggle)

    time.sleep(0.5)

    ship_to_search_input = wait.until(EC.visibility_of_element_located((By.XPATH, SELECT2_SEARCH_INPUT_XPATH)))
    ship_to_search_input.send_keys(SHIP_TO_SEARCH_TERM)

    click_matching_result(driver, SHIP_TO_SEARCH_TERM)

    # Expected delivery = today in India (IST). Billing date = the date from the message.
    today_ist = datetime.now(IST)
    billing_date = datetime.strptime(purchase_order["delivery_date"], "%Y-%m-%d")
    pick_date(driver, wait, EXPECTED_DATE_INPUT_XPATH, today_ist, "Expected delivery date")
    pick_date(driver, wait, BILLING_DATE_INPUT_XPATH, billing_date, "Billing date")

    # category_toggle = wait.until(EC.element_to_be_clickable((By.XPATH, CATEGORY_DROPDOWN_TOGGLE_XPATH)))
    # safe_click(driver, category_toggle)
    #
    # time.sleep(0.5)
    #
    # category_search_input = wait.until(EC.visibility_of_element_located((By.XPATH, SELECT2_SEARCH_INPUT_XPATH)))
    # category_search_input.send_keys(CATEGORY_SEARCH_TERM)
    #
    # click_matching_result(driver, CATEGORY_SEARCH_TERM)

    add_item_button = wait.until(EC.element_to_be_clickable((By.XPATH, ADD_ITEM_BUTTON_XPATH)))
    safe_click(driver, add_item_button)

    add_multiple_items_tab = wait.until(EC.element_to_be_clickable((By.XPATH, ADD_MULTIPLE_ITEMS_TAB_XPATH)))
    safe_click(driver, add_multiple_items_tab)

    for index, item in enumerate(reversed(purchase_order["items"])):
        if "buying_price_per_unit" not in item:
            raise RuntimeError(f"'{item.get('name', item.get('sku'))}' has no price in purchase_orders.json. Add the amount to that line in the message and convert again.")
        buying_price = item["buying_price_per_unit"]

        if index == 0:
            open_item_dropdown(driver, wait)

        item_search_term = str(item["sku"]).zfill(4)

        item_search_input = wait.until(EC.visibility_of_element_located((By.XPATH, SELECT2_SEARCH_INPUT_XPATH)))
        item_search_input.send_keys(item_search_term)

        time.sleep(2)

        click_item_result(driver, item_search_term)

        item_price_input = wait.until(EC.element_to_be_clickable((By.XPATH, ITEM_PRICE_INPUT_XPATH)))
        item_price_input.clear()
        item_price_input.send_keys(str(buying_price))

        item_qty_input = wait.until(EC.element_to_be_clickable((By.XPATH, ITEM_QTY_INPUT_XPATH)))
        item_qty_input.clear()
        item_qty_input.send_keys(str(item["quantity"]))

        item_add_button = wait.until(EC.element_to_be_clickable((By.XPATH, ITEM_ADD_BUTTON_XPATH)))
        safe_click(driver, item_add_button)

        time.sleep(0.5)

    time.sleep(10000)
    driver.quit()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        if DRIVER is not None:
            save_debug(DRIVER)
        raise

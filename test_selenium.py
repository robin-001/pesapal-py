import json
import time
from urllib.parse import urlparse, parse_qs

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC


def wait_for_network_response(driver, url_fragment, timeout=30):
    """
    Poll Chrome's performance log for a Network.responseReceived event whose
    URL contains url_fragment. Returns {'status', 'url'} or raises TimeoutError.
    """
    deadline = time.time() + timeout
    seen_urls = []

    while time.time() < deadline:
        for entry in driver.get_log("performance"):
            try:
                message = json.loads(entry["message"])["message"]
            except (KeyError, ValueError):
                continue

            if message.get("method") != "Network.responseReceived":
                continue

            response = message.get("params", {}).get("response", {})
            url = response.get("url", "")
            seen_urls.append((response.get("status"), url))

            if url_fragment in url:
                return {"status": response.get("status"), "url": url}

        time.sleep(0.5)

    print("--- Network responses observed (no match) ---")
    for status, url in seen_urls:
        print(f"  {status}  {url}")
    print("--- end ---")

    raise TimeoutError(
        f"No network response matching '{url_fragment}' within {timeout}s"
    )


MTN_PREFIXES = {
    "77", "78", "76","79","39"
}

AIRTEL_PREFIXES = {
    "70", "75", "74", "20"
}


def detect_mno(phone_number):
    """
    Returns 'mtn' or 'airtel'
    """
    import re

    number = phone_number.replace("+256", "")
    number = re.sub(r"\s0", "", number)
    print(number)

    if number.startswith("256"):
        number = number[3:]

    prefix = number[:2]

    if prefix in MTN_PREFIXES:
        return "mtn"

    if prefix in AIRTEL_PREFIXES:
        return "airtel"

    raise ValueError(f"Unknown network prefix: {prefix}")


def initiate_mobile_money_payment(
        redirect_url,
        phone_number,
        timeout=30,
        click_timeout=5):

    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1280,800")
    options.set_capability("goog:loggingPrefs", {"performance": "ALL"})
    driver = webdriver.Chrome(options=options)

    try:
        driver.get(redirect_url)

        wait = WebDriverWait(driver, timeout)
        click_wait = WebDriverWait(driver, click_timeout)

        mno = detect_mno(phone_number)

        # Normalize to 07XXXXXXXX
        normalized = phone_number.replace("+256", "")

        if normalized.startswith("256"):
            normalized = normalized[3:]

        print(f"Detected network: {mno}")

        if mno == "mtn":

            # Select MTN payment option if radio exists
            try:
                mtn_radio = click_wait.until(
                    EC.element_to_be_clickable(
                        (
                            By.XPATH,
                            "//input[@type='radio' and contains(@onclick,'MTN')]"
                        )
                    )
                )
                mtn_radio.click()
            except:
                pass

            phone_field = wait.until(
                EC.visibility_of_element_located(
                    (By.ID, "PhoneNumber3")
                )
            )

        else:

            # Select Airtel payment option if radio exists
            try:
                airtel_radio = click_wait.until(
                    EC.element_to_be_clickable(
                        (
                            By.XPATH,
                            "//input[@type='radio' and contains(@onclick,'AIRTEL')]"
                        )
                    )
                )
                airtel_radio.click()
            except:
                pass

            phone_field = wait.until(
                EC.visibility_of_element_located(
                    (By.ID, "PhoneNumber8")
                )
            )

        phone_field.clear()
        phone_field.send_keys(normalized)

        proceed_button = click_wait.until(
            EC.element_to_be_clickable(
                (By.ID, "submitFormBtn")
            )
        )

        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});",
            proceed_button
        )

        form_data = driver.execute_script(
            """
            var btn = document.getElementById('submitFormBtn');
            var form = btn ? btn.closest('form') : document.querySelector('form');
            if (!form) return null;
            var fields = {};
            form.querySelectorAll('input, select, textarea').forEach(function(el) {
                if (!el.name) return;
                if ((el.type === 'radio' || el.type === 'checkbox') && !el.checked) return;
                fields[el.name] = el.value;
            });
            return {action: form.action, method: form.method, fields: fields};
            """
        )

        if form_data:
            print(f"Submitting form -> {form_data['method'].upper()} {form_data['action']}")
            print("Form values being sent:")
            for name, value in form_data["fields"].items():
                print(f"  {name} = {value}")
        else:
            print("No form found to log values from.")

        proceed_button.click()

        print("Payment request submitted, waiting for redirect...")

        # Wait until the page redirects back with a ResponseId in the URL
        wait.until(lambda drv: "ResponseId=" in drv.current_url)

        final_url = driver.current_url
        query = parse_qs(urlparse(final_url).query)
        tracking_id = query.get("OrderTrackingId", [None])[0]
        response_id = query.get("ResponseId", [None])[0]

        print(f"Redirected to: {final_url}")
        print(f"OrderTrackingId: {tracking_id}")
        print(f"ResponseId: {response_id}")

        return {
            "success": True,
            "trackingId": tracking_id,
            "responseId": response_id,
        }

    except Exception as ex:
        import traceback
        print(f"Payment initiation failed [{type(ex).__name__}]: {ex}")
        traceback.print_exc()
        print("Current URL:", driver.current_url)
        print("iframes on page:", len(driver.find_elements(By.TAG_NAME, "iframe")))
        return {
            "success": False,
            "trackingId": None,
            "responseId": None,
        }

    finally:
        driver.quit()

print("Hello")
print(detect_mno("+256775065459"))

redirect_url="https://pay.pesapal.com/iframe/PesapalIframe3/Index?OrderTrackingId=f1333810-7d03-413e-8bf9-da3b2d236b8b"

result = initiate_mobile_money_payment(redirect_url, "+256775065459")
print("Result:", result)

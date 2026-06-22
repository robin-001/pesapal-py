"""Selenium-based mobile money helper.

The Pesapal mobile-money flow happens on a hosted iframe page (the
``redirect_url`` returned by ``SubmitOrderRequest``). There is no public JSON
endpoint to trigger the STK push directly, so this module drives a headless
browser to submit the prepopulated form and waits for Pesapal to redirect back
with a ``ResponseId``.

This module requires the optional ``mobilemoney`` extra::

    pip install "pesapal-python[mobilemoney]"
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from .exceptions import PesapalMobileMoneyError
from .models import MobileMoneyResult

try:
    from selenium import webdriver
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait

    _SELENIUM_AVAILABLE = True
except ImportError:  # pragma: no cover - optional dependency
    _SELENIUM_AVAILABLE = False


def _build_driver(headless: bool):
    options = webdriver.ChromeOptions()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1280,800")
    return webdriver.Chrome(options=options)


def initiate_mobile_money_payment(
    redirect_url: str,
    *,
    headless: bool = True,
    timeout: int = 60,
    click_timeout: int = 5,
    driver=None,
) -> MobileMoneyResult:
    """Submit the hosted Pesapal payment form and wait for the redirect.

    Args:
        redirect_url: The ``redirect_url`` from ``submit_order``.
        headless: Run Chrome without a visible window (default ``True``).
        timeout: Seconds to wait for the post-submit redirect.
        click_timeout: Seconds to wait for clickable elements (radios/button).
        driver: Optional pre-built Selenium WebDriver to use instead of
            creating one. When supplied, the caller is responsible for quitting.

    Returns:
        A :class:`~pesapal.models.MobileMoneyResult`.
    """
    if not _SELENIUM_AVAILABLE:
        raise PesapalMobileMoneyError(
            "Selenium is not installed. Install the optional extra: "
            'pip install "pesapal-python[mobilemoney]"'
        )

    owns_driver = driver is None
    if owns_driver:
        driver = _build_driver(headless)

    try:
        driver.get(redirect_url)

        wait = WebDriverWait(driver, timeout)
        click_wait = WebDriverWait(driver, click_timeout)

        # The phone number is prepopulated on the hosted form; just locate the
        # submit button and click it once it is interactable.
        proceed_button = click_wait.until(
            EC.element_to_be_clickable((By.ID, "submitFormBtn"))
        )
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", proceed_button
        )
        proceed_button.click()

        # Pesapal processes the request and redirects back with a ResponseId.
        wait.until(lambda drv: "ResponseId=" in drv.current_url)

        final_url = driver.current_url
        query = parse_qs(urlparse(final_url).query)
        tracking_id = query.get("OrderTrackingId", [None])[0]
        response_id = query.get("ResponseId", [None])[0]

        return MobileMoneyResult(
            success=True,
            tracking_id=tracking_id,
            response_id=response_id,
            final_url=final_url,
        )

    except Exception as exc:  # noqa: BLE001 - surface as a typed result
        current_url = None
        try:
            current_url = driver.current_url
        except Exception:  # pragma: no cover - driver may be dead
            pass
        return MobileMoneyResult(
            success=False,
            final_url=current_url,
            error=f"{type(exc).__name__}: {exc}",
        )

    finally:
        if owns_driver:
            driver.quit()

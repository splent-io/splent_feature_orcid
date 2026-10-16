"""
End-to-end tests for splent_feature_orcid.

The OAuth round trip needs real provider credentials, so the browser only
checks the door: the login page offers the provider.

Run with:  splent feature:test splent_feature_orcid --e2e
"""

import pytest
from selenium.webdriver.common.by import By
from splent_framework.environment.host import get_host_for_selenium_testing
from splent_framework.selenium.common import close_driver, initialize_driver


@pytest.fixture()
def browser():
    driver = initialize_driver()
    yield driver
    close_driver(driver)


def test_login_page_offers_orcid(browser):
    host = get_host_for_selenium_testing()
    browser.get(f"{host}/login")
    assert browser.find_elements(By.CSS_SELECTOR, "a.btn-orcid")

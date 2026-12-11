"""Constants for the NSKES integration."""

DOMAIN = "nskes"

# API URLs
API_BASE_URL = "https://narod.nskes.ru/"
API_URL_LOGIN = "login/"
API_URL_DEBTS_ACCOUNTS = "debts/get-accounts/"
API_URL_POST_METER_READINGS = "debts/enter-meter-readings/"

# cookies
COOKIE_ADV_LK = "advanced-lk"
COOKIE_CSRF_LK = "_csrf-lk"

# config
CONF_USERNAME = "username"
CONF_PASSWORD = "password"

# login form
FORM_CSRF_TOKEN_FIELD = "_csrf-lk"
FORM_TYPE_LOGIN_FIELD = "type_login"
FORM_LOGIN_FIELD = "Login[login]"
FORM_PWD_FIELD = "Login[password]"

FORM_TYPE_LOGIN_EMAIL = "email"
FORM_TYPE_LOGIN_PHONE = "phone"

# meters
METER_STATE_STATUS_WORKING = "working"
METER_MPI_STATUS_OK = "ok"
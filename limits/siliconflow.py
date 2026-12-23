"""SiliconFlow balance, international (key) and China (console cookie). Format from CodexBar (MIT)."""
from .common import LimitError, SignInAgain, bearer, cookie, key_source, report, request, usd, window

CHINA = "https://cloud.siliconflow.cn"
PAGE = f"{CHINA}/me/expensebill"


def balance(text):
    return report("SiliconFlow", [window("Balance", money=f"{text} left")])


def parse(body):
    if body.get("code") == 30014:
        raise SignInAgain("SiliconFlow refused the key. Check it in the settings")
    if body.get("code") != 20000 or not body.get("status"):
        raise LimitError("SiliconFlow refused the balance query")
    return balance(usd(float(body["data"]["totalBalance"])))


def fetch(key):
    return [parse(request("https://api.siliconflow.com/v1/user/info", bearer(key)))]


def parse_wallet(body):
    if body.get("code") != 20000:
        raise LimitError("SiliconFlow did not return the wallet")
    # Whole numbers as text. 10**12 of them are one yuan.
    return balance(f"¥{int(body['data']['financialInfo']['balance']) / 10**12:,.2f}")


def fetch_china(value):
    # Only a header of the billing page says which account the login is for.
    subject = request(PAGE, {**cookie(value), "Accept": "text/html"}, read=lambda reply: reply.headers.get("x-subject-id"))
    if not subject:
        raise SignInAgain("Paste a new SiliconFlow cookie")
    headers = {**cookie(value), "Referer": PAGE, "x-subject-id": subject}
    return [parse_wallet(request(f"{CHINA}/walletd-server/api/v1/subject/profile/peek", headers))]


SOURCES = [key_source("siliconflow", "SiliconFlow", "SILICONFLOW_API_KEY", "A key from cloud.siliconflow.com", fetch),
           key_source("siliconflow-cn", "SiliconFlow China", "SILICONFLOW_COOKIE",
                      "The Cookie header of a signed-in cloud.siliconflow.cn request", fetch_china)]

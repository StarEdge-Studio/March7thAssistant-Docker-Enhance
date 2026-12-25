import json
import os
import re
import sys
import time
from typing import Any

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from webui.backend.profiles import extract_profile_identity


def write_status(
    status_file: str,
    status: str,
    message: str = "",
    extra: dict[str, Any] | None = None,
) -> None:
    try:
        payload: dict[str, Any] = {
            "status": status,
            "message": message,
            "timestamp": time.time(),
        }
        if extra:
            payload.update(extra)
        tmp_file = status_file + ".tmp"
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp_file, status_file)
    except Exception as e:
        print(f"写入二维码状态失败: {e}", flush=True)


def _query_roles_in_browser(driver: Any) -> tuple[str, list, bool]:
    """
    通过已登录浏览器上下文调用米哈游角色绑定接口，直接获取当前通行证下的星铁游戏 UID。
    返回 (primary_uid, all_uids, api_ok)。
    """
    if driver is None:
        return "", [], False

    try:
        driver.switch_to.default_content()
        driver.set_script_timeout(8)
        res = driver.execute_async_script(
            """
            const done = arguments[arguments.length - 1];
            (async () => {
                const ctrl = new AbortController();
                const timer = setTimeout(() => ctrl.abort(), 4500);
                try {
                    const resp = await fetch(
                        "https://api-takumi.mihoyo.com/binding/api/getUserGameRolesByCookie?game_biz=hkrpg_cn",
                        { credentials: "include", signal: ctrl.signal }
                    );
                    const data = await resp.json();
                    const list = (data && data.data && Array.isArray(data.data.list)) ? data.data.list : [];
                    const uids = [];
                    let primaryUid = "";
                    for (const r of list) {
                        const g = String((r && r.game_uid) || "").trim();
                        if (/^\\d{9}$/.test(g)) {
                            if (!uids.includes(g)) uids.push(g);
                            if (!primaryUid || r.is_chosen) primaryUid = g;
                        }
                    }
                    done({ ok: data && data.retcode === 0, uid: primaryUid, uids: uids });
                } catch (e) {
                    done({ ok: false, uid: "", uids: [] });
                } finally {
                    clearTimeout(timer);
                }
            })();
            """
        )
        if isinstance(res, dict):
            primary_uid = str(res.get("uid") or "").strip()
            all_uids = [str(x).strip() for x in (res.get("uids") or []) if re.fullmatch(r"\d{9}", str(x).strip())]
            return primary_uid, all_uids, bool(res.get("ok"))
    except Exception:
        pass
    return "", [], False


def _extract_browser_identity(cloud_game: Any, profile_dir: str) -> tuple[str, str, list, bool]:
    """
    从当前已登录的云游戏浏览器会话（DOM、localStorage、Cookies、角色查询接口及 LevelDB）中提取
    米哈游通行证 ID (mihoyo_aid) 与星穹铁道游戏 UID (game_uid)。
    返回 (aid, primary_uid, all_uids, roles_api_ok)。
    """
    aid = ""
    uid = ""
    all_uids: list = []
    roles_api_ok = False
    driver = getattr(cloud_game, "driver", None)

    for _ in range(8):
        if driver is not None:
            try:
                driver.switch_to.default_content()
            except Exception:
                pass

            # 1. 从云游戏欢迎卡片 DOM (div.user-aid.wel-card__aid) 提取通行证 AID
            if not aid:
                try:
                    els = driver.find_elements(
                        By.CSS_SELECTOR, "div.user-aid.wel-card__aid, [class*='wel-card__aid'], .user-aid"
                    )
                    for el in els:
                        txt = (el.text or el.get_attribute("textContent") or "").strip()
                        m = re.search(r"([1-9]\d{4,12})", txt)
                        if m:
                            aid = m.group(1)
                            break
                except Exception:
                    pass

            # 2. 从 window.localStorage 提取 accountId / aid / role_id
            if not aid or not uid:
                try:
                    ls_data = driver.execute_script(
                        """
                        const out = { aid: "", uid: "" };
                        try {
                            for (let i = 0; i < window.localStorage.length; i++) {
                                const k = window.localStorage.key(i) || "";
                                const mKey = k.match(/PAYMENT_ABTEST([1-9]\\d{4,12})/);
                                if (mKey && !out.aid) {
                                    out.aid = mKey[1];
                                }
                                const raw = window.localStorage.getItem(k) || "";
                                if (!raw) continue;
                                if (k.includes("clgm-web-app-analysis") || raw.includes("accountId") || raw.includes("app_login_session")) {
                                    const mAcc = raw.match(/"accountId"\\s*:\\s*"([1-9]\\d{4,12})"/g);
                                    if (mAcc && mAcc.length > 0) {
                                        const last = mAcc[mAcc.length - 1].match(/([1-9]\\d{4,12})/);
                                        if (last && !out.aid) out.aid = last[1];
                                    }
                                    const mSess = raw.match(/"app_login_session"\\s*:\\s*"[0-9a-fA-F-]+_([1-9]\\d{4,12})_\\d+"/);
                                    if (mSess && !out.aid) out.aid = mSess[1];
                                }
                                if (k.includes("MIHOYO_H5LOG") || raw.includes("role_id") || raw.includes('"aid"')) {
                                    const mAid = raw.match(/"aid"\\s*:\\s*"([1-9]\\d{4,12})"/g);
                                    if (mAid && mAid.length > 0 && !out.aid) {
                                        const lastAid = mAid[mAid.length - 1].match(/([1-9]\\d{4,12})/);
                                        if (lastAid) out.aid = lastAid[1];
                                    }
                                    const mUid = raw.match(/"role_id"\\s*:\\s*"(\\d{9})"/g);
                                    if (mUid && mUid.length > 0 && !out.uid) {
                                        const lastUid = mUid[mUid.length - 1].match(/(\\d{9})/);
                                        if (lastUid) out.uid = lastUid[1];
                                    }
                                }
                            }
                        } catch (e) {}
                        return out;
                        """
                    )
                    if isinstance(ls_data, dict):
                        if not aid and ls_data.get("aid"):
                            aid = str(ls_data["aid"]).strip()
                        if not uid and ls_data.get("uid"):
                            uid = str(ls_data["uid"]).strip()
                except Exception:
                    pass

            # 3. 从 Cookies 提取 account_id / ltuid
            if not aid:
                try:
                    for ck in driver.get_cookies() or []:
                        ck_name = str(ck.get("name") or "")
                        ck_val = str(ck.get("value") or "").strip()
                        if ck_name in ("account_id", "account_id_v2", "ltuid", "ltuid_v2") and re.fullmatch(
                            r"[1-9]\d{4,12}", ck_val
                        ):
                            aid = ck_val
                            break
                except Exception:
                    pass

            # 4. 通过米哈游角色绑定接口查询星铁游戏 UID（刚扫码尚未进入云游戏画面时 localStorage 中还没有 role_id）
            if not uid and not roles_api_ok:
                api_uid, api_uids, roles_api_ok = _query_roles_in_browser(driver)
                if api_uids:
                    all_uids = api_uids
                if api_uid:
                    uid = api_uid

        # 5. 兜底从磁盘 LevelDB 提取
        if not aid or not uid:
            disk_ident = extract_profile_identity(profile_dir)
            if not aid and disk_ident.get("mihoyo_aid"):
                aid = disk_ident["mihoyo_aid"]
            if not uid and disk_ident.get("game_uid"):
                uid = disk_ident["game_uid"]

        if uid and uid not in all_uids:
            all_uids.append(uid)

        if aid and (uid or roles_api_ok):
            break
        time.sleep(0.5)

    return aid, uid, all_uids, roles_api_ok


def report_identity(cloud_game, profile_dir, status_file, already_logged_in=False):
    """子进程只报告结果。父进程在浏览器退出后统一校验并提交。"""
    write_status(status_file, "checking", "登录成功，正在校验米哈游账号身份信息...")
    aid, uid, all_uids, roles_ok = _extract_browser_identity(cloud_game, profile_dir)
    write_status(
        status_file,
        "verifying",
        "正在保存登录状态...",
        {
            "mihoyo_aid": aid,
            "game_uid": uid,
            "all_uids": all_uids,
            "roles_api_ok": roles_ok,
            "already_logged_in": already_logged_in,
        },
    )


def run_qr_login(
    profile_dir: str,
    status_file: str,
    qr_image_path: str,
) -> None:
    cancel_file = status_file + ".cancel"

    def is_cancelled() -> bool:
        return os.path.exists(cancel_file)

    write_status(status_file, "starting", "正在启动无头浏览器并加载云游戏页面...")

    from module.game import cloud_game

    try:
        if is_cancelled():
            return

        if not cloud_game.start_game_process(headless=True):
            if not is_cancelled():
                write_status(status_file, "failed", "无法启动云游戏浏览器进程，请重试。")
            return

        if is_cancelled():
            return

        write_status(status_file, "checking", "正在检查账号登录状态...")
        logged_in = cloud_game._check_login()
        if logged_in is None:
            write_status(status_file, "failed", "云游戏页面未就绪，请重试。")
            return
        if logged_in:
            report_identity(cloud_game, profile_dir, status_file, True)
            return

        if is_cancelled():
            return

        write_status(status_file, "fetching_qr", "未登录，正在获取米游社登录二维码...")
        cloud_game._switch_to_login_iframe()
        cloud_game._click_qr_login_button()
        qr_img = cloud_game._wait_and_get_qr_img()

        if os.path.exists(qr_image_path):
            try:
                os.remove(qr_image_path)
            except OSError:
                pass

        cloud_game._save_qr_from_src(qr_img, qr_image_path)
        write_status(
            status_file,
            "waiting_scan",
            "请使用米游社 App 扫描二维码（若二维码过期将自动刷新）",
        )

        start_wait = time.monotonic()
        timeout_sec = 300  # 5 分钟超时

        while time.monotonic() - start_wait < timeout_sec:
            if is_cancelled():
                return

            cloud_game.driver.switch_to.default_content()
            if cloud_game._check_login(timeout=1):
                report_identity(cloud_game, profile_dir, status_file)
                return
            try:
                cloud_game._switch_to_login_iframe()
            except Exception:
                # 手机确认时 iframe 可能消失，回到顶层重新检查。
                time.sleep(1)
                continue

            # 2. 检测扫码成功提示
            if cloud_game.driver.find_elements(By.XPATH, "//*[contains(text(), '扫码成功')]"):
                write_status(status_file, "scanned", "扫码成功！请在手机米游社上点击「确认登录」...")
                cloud_game.driver.switch_to.default_content()
                confirm_start = time.monotonic()
                while time.monotonic() - confirm_start < 60:
                    if is_cancelled():
                        return
                    if cloud_game._check_login(timeout=2):
                        report_identity(cloud_game, profile_dir, status_file, False)
                        return
                    time.sleep(1)
                if not is_cancelled():
                    write_status(status_file, "failed", "等待手机端点击确认登录超时。")
                return

            # 3. 检测二维码过期并自动刷新
            expired_els = cloud_game.driver.find_elements(By.CSS_SELECTOR, "div.qr-expired")
            if expired_els and expired_els[0].is_displayed():
                write_status(status_file, "refreshing", "二维码已过期，正在自动刷新...")
                try:
                    qr_wrap = cloud_game.driver.find_element(By.CSS_SELECTOR, "div.qr-wrap")
                    qr_wrap.click()
                    time.sleep(1)
                    WebDriverWait(cloud_game.driver, 10).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, "img.qr-loaded"))
                    )
                    qr_img = cloud_game.driver.find_element(By.CSS_SELECTOR, "img.qr-loaded")
                    cloud_game._save_qr_from_src(qr_img, qr_image_path)
                    write_status(status_file, "waiting_scan", "二维码已刷新，请使用米游社重新扫描")
                except Exception as e:
                    if not is_cancelled():
                        write_status(status_file, "failed", f"刷新二维码失败: {e}")
                    return

            time.sleep(2)

        if not is_cancelled():
            write_status(status_file, "failed", "二维码等待扫描超时（5 分钟）。")
    except Exception as e:
        if not is_cancelled():
            write_status(status_file, "failed", f"扫码登录过程发生异常: {e}")
    finally:
        if not cloud_game.stop_game():
            write_status(status_file, "failed", "浏览器未正常关闭，请重新检查登录状态。")


if __name__ == "__main__":
    run_qr_login(*sys.argv[1:])

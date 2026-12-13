"""First-run setup and integration management in Liquid Glass sheets.

Every change needs an explicit Confirm. Detection is read-only and runs off the Tk
thread. No AI intervention is enabled: Checkpoint on alert stays off unless the user
turns it on separately.
"""
import os
from pathlib import Path
from tkinter import filedialog

from .. import integrations as hub
from .data import config_path, read_provider
from .language import TR
from .sheets import Sheet

NAMES = {"claude": "Claude Code", "codex": "Codex", "blender": "Blender"}

TR.update({
    "Welcome to Checkpointer": "Checkpointer’a hoş geldiniz",
    "Checkpointer looks for Claude Code, Codex and Blender on this computer. Detection only checks known folders. Nothing is installed or changed without your confirmation, and AI intervention stays off.":
        "Checkpointer bu bilgisayarda Claude Code, Codex ve Blender’ı arar. Algılama yalnızca bilinen klasörlere bakar. Onayınız olmadan hiçbir şey kurulmaz veya değiştirilmez; YZ müdahalesi kapalı kalır.",
    "Integrations": "Entegrasyonlar",
    "Checking integrations": "Entegrasyonlar denetleniyor",
    "Installed": "Kurulu", "Not found": "Bulunamadı",
    "Quota data available": "Kota verisi var", "Usage only · quotas need the bridge": "Yalnız kullanım · kota için bağlantı gerekir",
    "Data unavailable": "Veri okunamadı",
    "Install the Checkpointer mod in Claude Code?\n\nA small reviewed mod is copied to {folder}. After each Claude Code turn, also in the Claude desktop app, it copies the 5-hour and weekly usage windows that Claude Code already measured, with their reset times, to Checkpointer’s data folder. It reads no prompt, message, token or password, sends nothing and calls no model.\n\nClaude Code loads it from its next start. Remove it any time in Settings › Integrations.":
        "Checkpointer modu Claude Code’a kurulsun mu?\n\nİncelenmiş küçük bir mod {folder} klasörüne kopyalanır. Claude masaüstü uygulaması dahil her Claude Code turundan sonra, Claude Code’un zaten ölçtüğü 5 saatlik ve haftalık kullanım pencerelerini sıfırlanma zamanlarıyla Checkpointer’ın veri klasörüne kopyalar. İstem, mesaj, anahtar veya parola okumaz; hiçbir şey göndermez, model çağırmaz.\n\nClaude Code onu bir sonraki açılışta yükler. İstediğiniz zaman Ayarlar › Entegrasyonlar’dan kaldırabilirsiniz.",
    "Install Checkpointer mod":
        "Checkpointer modunu kur",
    "Update Checkpointer mod":
        "Checkpointer modunu güncelle",
    "Remove Checkpointer mod":
        "Checkpointer modunu kaldır",
    "Checkpointer mod installed":
        "Checkpointer modu kurulu",
    "Checkpointer mod not installed":
        "Checkpointer modu kurulu değil",
    "Checkpointer mod needs an update":
        "Checkpointer modu güncellenmeli",
    "Another mod uses this name":
        "Bu adı başka bir mod kullanıyor",
    "Remove the Checkpointer mod from Claude Code? Only its own files are deleted.":
        "Checkpointer modu Claude Code’dan kaldırılsın mı? Yalnızca kendi dosyaları silinir.",
    "Mod installed. Restart Claude Code, or start a new session; usage appears after the next reply.":
        "Mod kuruldu. Claude Code’u yeniden başlatın veya yeni bir oturum açın; kullanım bir sonraki yanıttan sonra görünür.",
    "Mod removed. Claude Code stops loading it from its next start.":
        "Mod kaldırıldı. Claude Code bir sonraki açılıştan itibaren onu yüklemez.",
    "Connect the Checkpointer mod to read Claude's 5-hour and weekly usage, also in the desktop app. It copies only the windows Claude Code already measured.":
        "Claude’un 5 saatlik ve haftalık kullanımını masaüstü uygulamasında da okumak için Checkpointer modunu bağlayın. Mod yalnızca Claude Code’un zaten ölçtüğü pencereleri kopyalar.",
    "Add a Checkpointer limit alert to Claude Code?\n\nOnly a StopFailure hook for rate_limit is added to your user settings ({file}). A backup is saved first and other settings and hooks stay as they are. Hooks also run in the Claude desktop app. When a claude.ai usage limit stops a reply, Claude Code runs Checkpointer, which records only the time. AI Guard then shows “Limit reached” until the next reply or for at most 5 hours. This signal has no percentage or reset time.\n\nNo prompt is sent and no extra usage is created. Remove it any time in Settings › Integrations.":
        "Claude Code’a Checkpointer limit uyarısı eklensin mi?\n\nKullanıcı ayarlarınıza ({file}) yalnızca rate_limit için bir StopFailure hook’u eklenir. Önce yedek alınır; diğer ayarlar ve hook’lar olduğu gibi kalır. Hook’lar Claude masaüstü uygulamasında da çalışır. Bir claude.ai kullanım limiti yanıtı durdurduğunda Claude Code Checkpointer’ı çalıştırır; yalnızca zaman kaydedilir. YZ Koruması bir sonraki yanıta kadar veya en fazla 5 saat “Limit doldu” gösterir. Bu sinyalde yüzde veya sıfırlanma zamanı yoktur.\n\nİstem gönderilmez, ek kullanım oluşmaz. İstediğiniz zaman Ayarlar › Entegrasyonlar’dan kaldırabilirsiniz.",
    "Connect limit alert":
        "Limit uyarısını bağla",
    "Remove limit alert":
        "Limit uyarısını kaldır",
    "Connect status line bridge":
        "Durum satırı bağlantısını kur",
    "Remove status line bridge":
        "Durum satırı bağlantısını kaldır",
    "Limit alert connected":
        "Limit uyarısı bağlı",
    "Limit alert not connected":
        "Limit uyarısı bağlı değil",
    "Remove the Checkpointer limit alert hook from Claude Code? A backup is saved first. Other settings and hooks stay as they are.":
        "Checkpointer limit uyarısı hook’u Claude Code’dan kaldırılsın mı? Önce yedek alınır; diğer ayarlar ve hook’lar olduğu gibi kalır.",
    "Limit alert connected. It reacts the next time a claude.ai usage limit stops a reply.":
        "Limit uyarısı bağlandı. Bir claude.ai kullanım limiti bir sonraki kez yanıtı durdurduğunda devreye girer.",
    "Limit alert removed.":
        "Limit uyarısı kaldırıldı.",
    "Claude reports a reached limit":
        "Claude limitin dolduğunu bildiriyor",
    "A claude.ai usage limit stopped the last Claude reply. Claude Code reports no percentage or reset time for this; the alert clears after the next reply or after 5 hours.":
        "Bir claude.ai kullanım limiti son Claude yanıtını durdurdu. Claude Code bunun için yüzde veya sıfırlanma zamanı bildirmez; uyarı bir sonraki yanıttan sonra veya 5 saat içinde kalkar.",
    "Connect the limit alert to see when a claude.ai usage limit stops Claude, also in the desktop app.":
        "Bir claude.ai kullanım limitinin Claude’u durdurduğunu masaüstü uygulamasında da görmek için limit uyarısını bağlayın.",
    "Desktop app · status lines are not run": "Masaüstü uygulaması · durum satırı çalışmaz",
    "No quota in desktop app": "Masaüstünde kota yok",
    "The Claude desktop app does not run status line commands, so its quotas cannot reach Checkpointer. Quotas appear when you use Claude Code in a terminal (claude). The desktop app's own usage history is shown as unverified on the AI Guard page.":
        "Claude masaüstü uygulaması durum satırı komutlarını çalıştırmıyor; bu yüzden kotası Checkpointer’a ulaşamıyor. Claude Code’u terminalde (claude) kullandığınızda kotalar görünür. Masaüstü uygulamasının kendi kullanım geçmişi YZ Koruması sayfasında doğrulanmamış olarak gösterilir.",
    "Usage only · no quota windows": "Yalnız kullanım · kota penceresi yok",
    "Codex reports a reached limit": "Codex limitin dolduğunu bildiriyor",
    "Codex reports an exhausted limit or depleted workspace credits and sends no quota windows until it resets. Check the limit in Codex.":
        "Codex bir limitin dolduğunu veya çalışma alanı kredisinin bittiğini bildiriyor ve sıfırlanana kadar kota penceresi göndermiyor. Limiti Codex’te kontrol edin.",
    "The latest Codex usage event has no quota windows. Check again after the next reply.":
        "Son Codex kullanım kaydında kota penceresi yok. Bir sonraki yanıttan sonra yeniden denetleyin.", "Status line bridge connected": "Durum satırı bağlantısı kurulu",
    "Status line bridge not connected": "Durum satırı bağlantısı kurulu değil",
    "Another status line is in use": "Başka bir durum satırı kullanılıyor",
    "Claude settings unreadable": "Claude ayarları okunamadı",
    "Bridge unavailable in this build": "Bu sürümde bağlantı kullanılamıyor",
    "No connection needed": "Bağlantı gerekmez",
    "Selected": "Seçili", "Detected": "Algılandı",
    "Run setup again": "Kurulumu yeniden çalıştır",
    "Check again": "Yeniden denetle",
    "Connect Claude Code": "Claude Code’u bağla",
    "Disconnect Claude Code": "Claude Code bağlantısını kaldır",
    "Add Checkpointer as the Claude Code status line?\n\nOnly the statusLine entry in your user settings ({file}) changes. A backup is saved first and other settings stay as they are. Claude Code in a terminal then shows “Checkpointer · 5h … · 7d …” and Checkpointer can read both quota windows. The Claude desktop app does not run status lines.\n\nNo prompt is sent, no session is stopped and no extra usage is created. Remove it any time in Settings › Integrations.":
        "Checkpointer, Claude Code durum satırı olarak eklensin mi?\n\nYalnızca kullanıcı ayarlarınızdaki ({file}) statusLine girdisi değişir. Önce yedek alınır, diğer ayarlar olduğu gibi kalır. Terminaldeki Claude Code alt satırda “Checkpointer · 5h … · 7d …” gösterir ve Checkpointer iki kota penceresini okuyabilir. Claude masaüstü uygulaması durum satırı çalıştırmaz.\n\nİstem gönderilmez, oturum durdurulmaz, ek kullanım oluşmaz. İstediğiniz zaman Ayarlar › Entegrasyonlar’dan kaldırabilirsiniz.",
    "This copy of Checkpointer is not installed. The status line will point to this file, so keep it in place or install Checkpointer first.":
        "Bu Checkpointer kopyası kurulu değil. Durum satırı bu dosyayı gösterecek; dosyayı yerinde tutun veya önce Checkpointer’ı kurun.",
    "Remove the Checkpointer status line from Claude Code? A backup is saved first. Other settings stay as they are.":
        "Checkpointer durum satırı Claude Code’dan kaldırılsın mı? Önce yedek alınır, diğer ayarlar olduğu gibi kalır.",
    "Claude Code connected. Quotas appear after the next Claude Code reply.":
        "Claude Code bağlandı. Kotalar Claude Code’un bir sonraki yanıtından sonra görünür.",
    "Claude Code disconnected.": "Claude Code bağlantısı kaldırıldı.",
    "The change could not be saved. Nothing was modified.": "Değişiklik kaydedilemedi. Hiçbir şey değiştirilmedi.",
    "Choose Blender": "Blender seçin",
    "Ready": "Hazır", "Setup recommended": "Kurulum önerilir",
    "Optional · not found": "İsteğe bağlı · bulunamadı",
    "Recommended setup": "Önerilen kurulum",
    "Checkpointer recommends these connections for Claude Code:":
        "Checkpointer, Claude Code için şu bağlantıları önerir:",
    "Live quota in the Claude desktop app · Checkpointer mod": "Claude masaüstü uygulamasında canlı kota · Checkpointer modu",
    "Quota in the terminal · status line": "Terminalde kota · durum satırı",
    "Limit alert · records only the time a limit stops a reply":
        "Limit uyarısı · yalnızca limitin yanıtı durdurduğu zamanı kaydeder",
    "Other settings stay as they are, a backup is saved first and each one can be removed in Settings › Integrations. Nothing calls a model or creates extra usage.\n\nConfirm to set up all of them. Cancel to decide one by one.":
        "Diğer ayarlar olduğu gibi kalır, önce yedek alınır ve her biri Ayarlar › Entegrasyonlar’dan kaldırılabilir. Hiçbiri model çağırmaz veya ek kullanım oluşturmaz.\n\nHepsini kurmak için onaylayın. Tek tek karar vermek için iptal edin.",
    "Blender for Render Guard": "Render Guard için Blender",
    "Claude Code status line connected": "Claude Code durum satırı bağlandı",
    "Claude Code status line removed": "Claude Code durum satırı kaldırıldı",
    "Claude Code usage mod installed": "Claude Code kullanım modu kuruldu",
    "Claude Code usage mod removed": "Claude Code kullanım modu kaldırıldı",
    "Claude Code limit alert connected": "Claude Code limit uyarısı bağlandı",
    "Claude Code limit alert removed": "Claude Code limit uyarısı kaldırıldı",
    "Restart Claude Code or the Claude desktop app once. Usage appears after the next reply.":
        "Claude Code’u veya Claude masaüstü uygulamasını bir kez yeniden başlatın. Kullanım bir sonraki yanıttan sonra görünür.",
    "Not now · Render Guard also reads event logs": "Şimdi değil · Render Guard olay günlüklerini de okur", "Choose blender.exe…": "blender.exe seçin…",
    "Choose blender.exe": "blender.exe seçin",
    "Setup complete": "Kurulum tamamlandı",
    "You can change integrations any time in Settings › Integrations.":
        "Entegrasyonları istediğiniz zaman Ayarlar › Entegrasyonlar’dan değiştirebilirsiniz.",
    "Steps": "Adımlar",
    "Connect the status line bridge to show Claude quotas.": "Claude kotalarını göstermek için durum satırı bağlantısını kurun.",
    "Another status line is set. Checkpointer leaves it unchanged; add the bridge manually.":
        "Başka bir durum satırı ayarlı. Checkpointer onu değiştirmez; bağlantıyı elle ekleyin.",
    "Claude settings could not be read. Fix the JSON file, then check again.":
        "Claude ayarları okunamadı. JSON dosyasını düzeltip yeniden denetleyin.",
    "Install Blender or choose blender.exe. Render Guard also works with existing event logs.":
        "Blender’ı kurun veya blender.exe seçin. Render Guard mevcut olay günlükleriyle de çalışır.",
    "No Codex session from today or yesterday. Use Codex once, then check again.":
        "Bugün veya dün Codex oturumu yok. Codex’i bir kez kullanıp yeniden denetleyin.",
    "The latest Codex session has no usage event yet. Send one message in Codex.":
        "Son Codex oturumunda henüz kullanım kaydı yok. Codex’te bir mesaj gönderin.",
    "Two Codex sessions changed at the same moment. Check again in a few seconds.":
        "İki Codex oturumu aynı anda değişti. Birkaç saniye sonra yeniden denetleyin.",
    "The newest session could not be matched safely. Check again after the next reply.":
        "En yeni oturum güvenle eşleştirilemedi. Bir sonraki yanıttan sonra yeniden denetleyin.",
    "A data folder is a link or has an unexpected type. Checkpointer does not follow links.":
        "Bir veri klasörü bağlantı ya da beklenmeyen türde. Checkpointer bağlantıları izlemez.",
    "No recent Claude Code reply. Use Claude Code once, then check again.":
        "Yakın zamanda Claude Code yanıtı yok. Claude Code’u bir kez kullanıp yeniden denetleyin.",
    "The client's data folder was not found. Open the client and sign in once.":
        "İstemcinin veri klasörü bulunamadı. İstemciyi açıp bir kez oturum açın.",
    "The local data could not be read safely. Check again later.":
        "Yerel veriler güvenle okunamadı. Daha sonra yeniden denetleyin.",
    "Usage is visible. Quotas appear after the status line bridge sees a reply.":
        "Kullanım görünüyor. Kotalar, durum satırı bağlantısı bir yanıt gördükten sonra görünür.",
    "Render Guard uses this Blender for the commands shown in the README. No add-on is installed.":
        "Render Guard, README’deki komutlar için bu Blender’ı kullanır. Eklenti kurulmaz.",
})


class IntegrationsUI:
    """Mixin for Desktop. Uses Sheet, self.pool, self.prefs and self.change."""

    def off_thread(self, work, then):
        future = self.pool.submit(work)

        def wait():
            if not future.done():
                self.root.after(50, wait)
                return
            try:
                result = future.result()
            except Exception:  # never surface paths or parser details
                result = None
            then(result)
        self.root.after(50, wait)

    def survey(self):
        return hub.survey(lambda name: read_provider(name, cache={}))

    # ---------- text ----------

    def describe(self, status):
        lines = []
        if status.name == "blender":
            chosen = self.prefs.blender
            if chosen:
                lines.append(self.tr("Selected") + " · " + hub.blender_label(chosen))
            for path in status.locations:
                if not chosen or Path(path) != Path(chosen):
                    lines.append(self.tr("Detected") + " · " + hub.blender_label(path))
            if not status.locations and not chosen:
                lines.append(self.tr("Not found"))
        else:
            lines.append(self.tr("Installed" if status.installed else "Not found"))
            data = {"ok": "Quota data available",
                    "no_quota": "Usage only · quotas need the bridge" if status.name == "claude" else "Usage only · no quota windows",
                    "desktop_app": "Desktop app · status lines are not run",
                    "limit_reached": "Claude reports a reached limit" if status.name == "claude" else "Codex reports a reached limit"}
            lines.append(self.tr(data.get(status.data, "Data unavailable")))
        connection = {"connected": "Status line bridge connected", "absent": "Status line bridge not connected",
                      "other": "Another status line is in use", "invalid": "Claude settings unreadable",
                      "unavailable": "Bridge unavailable in this build"}
        lines.append(self.tr(connection.get(status.connection, "No connection needed")))
        mods = {"connected": "Checkpointer mod installed", "absent": "Checkpointer mod not installed",
                "outdated": "Checkpointer mod needs an update", "other": "Another mod uses this name"}
        if status.mod in mods:
            lines.append(self.tr(mods[status.mod]))
        if status.alert in ("absent", "connected"):
            lines.append(self.tr("Limit alert connected" if status.alert == "connected" else "Limit alert not connected"))
        return lines

    def verdict(self, status):
        """One plain word per app for people who do not read the details."""
        if status.name == "blender":
            found = self.prefs.blender or status.locations
            return "Ready" if found else "Optional · not found"
        if not status.installed:
            return "Not found"
        # Only something Checkpointer can connect counts; other steps are notes.
        open_steps = (status.mod in ("absent", "outdated") or status.connection == "absent"
                      or status.alert == "absent")
        return "Setup recommended" if open_steps else "Ready"

    def summary(self, statuses):
        body = []
        for status in statuses:
            verdict = self.verdict(status)
            mark = "✓" if verdict == "Ready" else ("›" if verdict == "Setup recommended" else "–")
            body.append(mark + "  " + NAMES[status.name] + "   ·   " + self.tr(verdict))
            body += ["   " + line for line in self.describe(status)]
            body += ["   › " + self.tr(step) for step in status.steps]
            body.append("")
        return "\n".join(body).rstrip()

    # ---------- first run ----------

    def setup_wizard(self):
        if self.dialog:
            self.root.after(500, self.setup_wizard)
            return
        if not Sheet(self, "Welcome to Checkpointer", self.tr(
                "Checkpointer looks for Claude Code, Codex and Blender on this computer. Detection only checks "
                "known folders. Nothing is installed or changed without your confirmation, and AI intervention "
                "stays off."), confirm=True).show():
            self.change(setup_done=True)
            return
        self.notice = self.tr("Checking integrations") + "…"
        self.draw()
        self.off_thread(self.survey, self.wizard_results)

    def wizard_results(self, statuses):
        self.notice = ""
        self.draw()
        if not statuses:
            self.inform("Integrations", "The local data could not be read safely. Check again later.")
            self.change(setup_done=True)
            return
        claude, codex, blender = statuses
        Sheet(self, "Integrations", self.summary(statuses)).show()
        done = []
        pending = [(label, action) for wanted, label, action in (
            (claude.mod in ("absent", "outdated"), "Live quota in the Claude desktop app · Checkpointer mod",
             self.connect_mod),
            (claude.connection == "absent", "Quota in the terminal · status line", self.connect_claude),
            (claude.alert == "absent", "Limit alert · records only the time a limit stops a reply",
             self.connect_alert)) if claude.installed and wanted]
        if pending:
            body = (self.tr("Checkpointer recommends these connections for Claude Code:") + "\n\n"
                    + "\n".join("›  " + self.tr(label) for label, _ in pending) + "\n\n"
                    + self.tr("Other settings stay as they are, a backup is saved first and each one can be removed "
                              "in Settings › Integrations. Nothing calls a model or creates extra usage.\n\n"
                              "Confirm to set up all of them. Cancel to decide one by one."))
            together = Sheet(self, "Recommended setup", body, confirm=True).show()
            for label, action in pending:
                if action(ask=not together):
                    done.append(label)
        if not self.prefs.blender:
            if self.choose_blender(blender, ask=len(blender.locations) > 1 or not blender.locations):
                done.append("Blender for Render Guard")
        self.change(setup_done=True)
        lines = ["✓  " + self.tr(label).split(" · ")[0] for label in done]
        body = "\n".join(lines) + ("\n\n" if lines else "")
        if any(action == self.connect_mod for label, action in pending if label in done):
            body += self.tr("Restart Claude Code or the Claude desktop app once. Usage appears after the next "
                            "reply.") + "\n\n"
        self.inform("Setup complete", body + self.tr("You can change integrations any time in Settings › "
                                                     "Integrations."))

    # ---------- actions ----------

    def connect_claude(self, ask=True):
        command = hub.bridge_command()
        if not command:
            return False
        body = self.tr("Add Checkpointer as the Claude Code status line?\n\nOnly the statusLine entry in your "
                       "user settings ({file}) changes. A backup is saved first and other settings stay as they "
                       "are. Claude Code in a terminal then shows “Checkpointer · 5h … · 7d …” and Checkpointer can "
                       "read both quota windows. The Claude desktop app does not run status lines.\n\nNo prompt is sent, no session is stopped and no extra usage is created. "
                       "Remove it any time in Settings › Integrations.", file=self.settings_label())
        launcher = os.environ.get("CHECKPOINTER_LAUNCHER", "")
        if launcher and "\\programs\\checkpointer\\" not in launcher.lower():
            body += "\n\n" + self.tr("This copy of Checkpointer is not installed. The status line will point to "
                                     "this file, so keep it in place or install Checkpointer first.")
        if ask and not Sheet(self, "Connect Claude Code", body, confirm=True).show():
            return False
        try:
            hub.connect_claude(command, self.backups())
        except (ValueError, OSError):
            self.inform("Connect Claude Code", "The change could not be saved. Nothing was modified.")
            return False
        self.record("Settings", "Claude Code status line connected")
        if ask:
            self.inform("Connect Claude Code", "Claude Code connected. Quotas appear after the next Claude Code reply.")
        return True

    def connect_mod(self, ask=True):
        folder = hub.mod_folder()
        try:
            shown = "%USERPROFILE%\\" + str(folder.relative_to(Path.home()))
        except ValueError:
            shown = folder.name
        if ask and not Sheet(self, "Install Checkpointer mod", self.tr("Install the Checkpointer mod in Claude Code?\n\nA small reviewed mod is copied to {folder}. After each Claude Code turn, also in the Claude desktop app, it copies the 5-hour and weekly usage windows that Claude Code already measured, with their reset times, to Checkpointer’s data folder. It reads no prompt, message, token or password, sends nothing and calls no model.\n\nClaude Code loads it from its next start. Remove it any time in Settings › Integrations.", folder=shown),
                     confirm=True).show():
            return False
        try:
            hub.connect_mod(config_path().with_name("claude-usage.json"))
        except (ValueError, OSError):
            self.inform("Install Checkpointer mod", "The change could not be saved. Nothing was modified.")
            return False
        self.record("Settings", "Claude Code usage mod installed")
        if ask:
            self.inform("Install Checkpointer mod", "Mod installed. Restart Claude Code, or start a new session; usage "
                                                "appears after the next reply.")
        return True

    def disconnect_mod(self):
        if not Sheet(self, "Remove Checkpointer mod", self.tr(
                "Remove the Checkpointer mod from Claude Code? Only its own files are deleted."), confirm=True).show():
            return
        try:
            hub.disconnect_mod()
        except (ValueError, OSError):
            self.inform("Remove Checkpointer mod", "The change could not be saved. Nothing was modified.")
            return
        self.record("Settings", "Claude Code usage mod removed")
        self.inform("Remove Checkpointer mod", "Mod removed. Claude Code stops loading it from its next start.")

    def connect_alert(self, ask=True):
        command = hub.hook_command()
        if not command:
            return False
        if ask and not Sheet(self, "Connect limit alert", self.tr("Add a Checkpointer limit alert to Claude Code?\n\nOnly a StopFailure hook for rate_limit is added to your user settings ({file}). A backup is saved first and other settings and hooks stay as they are. Hooks also run in the Claude desktop app. When a claude.ai usage limit stops a reply, Claude Code runs Checkpointer, which records only the time. AI Guard then shows “Limit reached” until the next reply or for at most 5 hours. This signal has no percentage or reset time.\n\nNo prompt is sent and no extra usage is created. Remove it any time in Settings › Integrations.", file=self.settings_label()),
                     confirm=True).show():
            return False
        try:
            hub.connect_hook(command, self.backups())
        except (ValueError, OSError):
            self.inform("Connect limit alert", "The change could not be saved. Nothing was modified.")
            return False
        self.record("Settings", "Claude Code limit alert connected")
        if ask:
            self.inform("Connect limit alert", "Limit alert connected. It reacts the next time a claude.ai usage limit "
                                           "stops a reply.")
        return True

    def disconnect_alert(self):
        if not Sheet(self, "Remove limit alert", self.tr(
                "Remove the Checkpointer limit alert hook from Claude Code? A backup is saved first. Other settings "
                "and hooks stay as they are."), confirm=True).show():
            return
        try:
            hub.disconnect_hook(self.backups())
        except (ValueError, OSError):
            self.inform("Remove limit alert", "The change could not be saved. Nothing was modified.")
            return
        self.record("Settings", "Claude Code limit alert removed")
        self.inform("Remove limit alert", "Limit alert removed.")

    def disconnect_claude(self):
        if not Sheet(self, "Disconnect Claude Code", self.tr(
                "Remove the Checkpointer status line from Claude Code? A backup is saved first. Other settings "
                "stay as they are."), confirm=True).show():
            return
        try:
            hub.disconnect_claude(self.backups())
        except (ValueError, OSError):
            self.inform("Disconnect Claude Code", "The change could not be saved. Nothing was modified.")
            return
        self.record("Settings", "Claude Code status line removed")
        self.inform("Disconnect Claude Code", "Claude Code disconnected.")

    def choose_blender(self, status, ask=True):
        """Pick the Blender Render Guard uses. One detected copy is taken without a question."""
        paths = [str(p) for p in status.locations]
        if len(paths) == 1 and not ask:
            self.change(blender=paths[0])
            return True
        options = [hub.blender_label(p) + "   " + Path(p).parent.name for p in paths]
        options += [self.tr("Choose blender.exe…"), self.tr("Not now · Render Guard also reads event logs")]
        picked = Sheet(self, "Choose Blender", options=options).show()
        if picked is None or picked == len(paths)+1:
            return False
        if picked < len(paths):
            self.change(blender=paths[picked])
            return True
        chosen = filedialog.askopenfilename(parent=self.root, title=self.tr("Choose blender.exe"),
                                            filetypes=[("Blender", "blender.exe blender")])
        if chosen and Path(chosen).is_absolute() and Path(chosen).name.lower() in ("blender.exe", "blender"):
            self.change(blender=str(Path(chosen)))
            return True
        return False

    def backups(self):
        return config_path().with_name("backups")

    def settings_label(self):
        path = hub.settings_path()
        home = Path.home()
        try:
            return "%USERPROFILE%\\" + str(path.relative_to(home)) if os.name == "nt" else "~/" + str(path.relative_to(home))
        except ValueError:
            return path.name

    # ---------- settings ----------

    def integrations(self):
        if self.dialog:
            return
        self.notice = self.tr("Checking integrations") + "…"
        self.draw()
        self.off_thread(self.survey, self.manage)

    def manage(self, statuses):
        self.notice = ""
        self.draw()
        if not statuses:
            self.inform("Integrations", "The local data could not be read safely. Check again later.")
            return
        options = [NAMES[s.name] + "   ·   " + self.tr(self.verdict(s)) for s in statuses]
        options.append(self.tr("Run setup again"))
        picked = Sheet(self, "Integrations", options=options).show()
        if picked is None:
            return
        if picked == len(statuses):
            self.setup_wizard()
            return
        status = statuses[picked]
        body = "\n".join(self.describe(status))
        if status.steps:
            body += "\n\n" + self.tr("Steps") + "\n" + "\n".join("› " + self.tr(s) for s in status.steps)
        if status.name == "blender":
            body += "\n\n" + self.tr("Render Guard uses this Blender for the commands shown in the README. "
                                     "No add-on is installed.")
        Sheet(self, NAMES[status.name], body).show()
        if status.name == "claude":
            actions = []
            if status.mod == "absent":
                actions.append(("Install Checkpointer mod", self.connect_mod))
            elif status.mod == "outdated":
                actions.append(("Update Checkpointer mod", self.connect_mod))
            if status.mod in ("connected", "outdated"):
                actions.append(("Remove Checkpointer mod", self.disconnect_mod))
            if status.connection in ("absent", "connected"):
                actions.append(("Connect status line bridge", self.connect_claude) if status.connection == "absent"
                               else ("Remove status line bridge", self.disconnect_claude))
            if status.alert in ("absent", "connected"):
                actions.append(("Connect limit alert", self.connect_alert) if status.alert == "absent"
                               else ("Remove limit alert", self.disconnect_alert))
            if actions:
                picked = Sheet(self, "Claude Code", options=[self.tr(label) for label, _ in actions]).show()
                if picked is not None:
                    actions[picked][1]()
        elif status.name == "blender":
            self.choose_blender(status)
        self.draw()

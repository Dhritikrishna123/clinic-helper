"""Build local theme assets from the pinned Keycloak distribution and app."""
from pathlib import Path
import shutil
import subprocess
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1]
theme = root / "infra/keycloak/theme/login"
assets = theme / "resources"
assets.mkdir(parents=True, exist_ok=True)
version = "26.8.4"
jar = root / ".dev-logs" / f"themes-{version}.jar"
if not jar.exists():
    container = subprocess.check_output(
        ["docker", "create", f"quay.io/keycloak/keycloak:{version}"], text=True
    ).strip()
    try:
        source = f"/opt/keycloak/lib/lib/main/org.keycloak.keycloak-themes-{version}.jar"
        subprocess.run(["docker", "cp", f"{container}:{source}", str(jar)], check=True)
    finally:
        subprocess.run(["docker", "rm", "-v", container], check=True)

with ZipFile(jar) as archive:
    def customize(file: str, anchor: str, replacement: str) -> None:
        source = archive.read("theme/base/login/" + file).decode()
        if source.count(anchor) != 1:
            raise RuntimeError(f"Review Keycloak changes in {file}")
        (theme/file).parent.mkdir(exist_ok=True, parents=True)
        (theme/file).write_text(source.replace(anchor, replacement), encoding="utf8")

    # Keep the provider's challenge, WebAuthn and submission code intact.
    customize("resources/js/webauthnRegister.js", "window.prompt(initLabelPrompt, initLabel)",
              'document.getElementById("device-name").value.trim() || initLabel')
    customize("webauthn-register.ftl", '<input type="submit"', """
        <p>Use your own phone, security key or device lock. On shared computers, choose a personal device.</p>
        <label for="device-name">Passkey name</label>
        <input id="device-name" type="text" maxlength="48" value="My passkey" autocomplete="off">
        <input type="submit" """)
    # Prevent a click before the provider's module has attached the handler.
    register = theme / "webauthn-register.ftl"
    ready = register.read_text(encoding="utf8").replace(
        'id="registerWebAuthn"', 'disabled id="registerWebAuthn"'
    ).replace('registerButton.addEventListener', 'registerButton.disabled = false; registerButton.addEventListener')
    register.write_text(ready, encoding="utf8")
    customize("template.ftl", '<div class="${properties.kcFormCardClass!}">',
        """<div class="desk-body">
        <div class="brand"><span aria-hidden="true">✚</span> Clinic Desk</div>""")
    file=theme/"template.ftl"
    text=file.read_text(encoding="utf8")
    file.write_text(text.replace("</body>",'<a class="back" href="http://localhost:3000/en<#if realm.name == "platform-local">/admin</#if>">← Back to sign in</a></body>'),encoding="utf8")

shutil.copyfile(root/"frontend/public/practice.svg",assets/"practice.svg")
for name, weight in [("lexend",500),("source-sans-3",400),("source-sans-3",600)]:
    font=f"{name}-latin-{weight}-normal.woff2"
    shutil.copyfile(root/"frontend/node_modules/@fontsource"/name/"files"/font,assets/font)

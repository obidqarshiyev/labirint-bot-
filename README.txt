INTELLEKTUAL KVEST BOT — BOSHLANG‘ICH VERSIYA

1) Python 3.10 yoki yangiroq versiyani o‘rnating.
2) Terminalda loyiha papkasiga kiring.
3) Kutubxonani o‘rnating:
   pip install -r requirements.txt
4) Telegramda @BotFather orqali /newbot buyrug‘i bilan bot yarating va token oling.
5) Telegram profilingizning raqamli user ID sini aniqlang (masalan, @userinfobot orqali).
6) BOT_TOKEN va ADMIN_ID muhit o‘zgaruvchilarini belgilang.
   Linux/macOS:
     export BOT_TOKEN='BOTFATHER_BERGAN_TOKEN'
     export ADMIN_ID='SIZNING_RAQAMLI_ID'
     python bot.py
   Windows PowerShell:
     $env:BOT_TOKEN='BOTFATHER_BERGAN_TOKEN'
     $env:ADMIN_ID='SIZNING_RAQAMLI_ID'
     python bot.py

ADMIN BUYRUQLARI
/setstage 1 | Savol matni | To‘g‘ri javob | havola_kodi
/link 1
/status
/help

MISOL
/setstage 1 | Dunyodagi eng katta orol qaysi? | Madagaskar | madagaskar
/setstage 2 | Fransiya poytaxti qaysi? | Parij | parij
/link 1

Eslatma: /link 1 chiqargan havola bosilganda foydalanuvchining 1-bosqichdan o‘tgani qayd etilib, 2-bosqich savoli ochiladi. Havola kodi javob bilan bog‘liq bo‘lishi mumkin. Telegram start-parametri 64 belgigacha bo‘lishi kerak.

XAVFSIZLIK VA O‘YIN MANTIG‘I
Bu dastlabki MVP. Umumiy havolani olgan har kim uni bosishi mumkin; bot ketma-ket bosqichlarni tekshiradi, ammo havolaning o‘zini maxfiy javob isboti deb hisoblaydi. Havola boshqa ishtirokchiga uzatilsa, u ham undan foydalanishi mumkin. Kuchliroq nazorat uchun keyingi versiyada foydalanuvchi botga javobni yozishi yoki har bir ishtirokchiga alohida imzolangan havola berilishi mumkin.

Ma’lumotlar kvest.sqlite3 faylida saqlanadi. Bot ishlayotgan qurilmada ushbu faylni saqlab qo‘ying.

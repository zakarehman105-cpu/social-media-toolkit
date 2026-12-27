# MediaKit — Local version + Cookies setup

## 1) Local version (best, free — tumhari apni residential IP)
1. Zip unzip karo.
2. Python install karo (python.org, "Add to PATH" tick) aur FFmpeg
   (Windows: gyan.dev builds, PATH mein add karo).
3. Windows: `start.bat` double-click. Mac/Linux: `./start.sh`
4. Browser mein http://127.0.0.1:8000 khul jayega.
Ghar ki IP se RedNote/YouTube/Bilibili block nahi hote.

## 2) Cookies (Render wali site ke liye)
Apne hi account ki cookies, sirf tum khud set karoge — kisi ko bhejna mat.
1. Chrome mein apne account se login karo (YouTube / RedNote waghera).
2. "Get cookies.txt LOCALLY" extension se cookies.txt export karo.
3. Local version: file ko project folder mein `cookies.txt` naam se rakh do.
4. Render: cookies.txt ko base64 mein badlo
   (Windows PowerShell: [Convert]::ToBase64String([IO.File]::ReadAllBytes("cookies.txt")) | Set-Clipboard)
   phir Render dashboard > mediakit > Environment > Add:
   Key: YTDLP_COOKIES_B64   Value: (paste)
   Save karte hi site redeploy hogi. /api/health mein
   "owner_cookies_configured": true dikhega.
Cookies expire hoti hain — jab phir login error aye, dobara export kar do.

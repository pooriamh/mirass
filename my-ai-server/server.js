// server.js
// سرور واسط بین سایت میراث و API هوش مصنوعی
// این فایل دقیقاً با قراردادی که تو کد HTML سایت وجود داره هماهنگه:
//   POST http://127.0.0.1:5000/chat   body: { message: "..." }
//   جواب: { answer: "..." }  یا  { error: "..." }

import "dotenv/config";
import http from "http";

// ★★★ این دو مقدار رو با اطلاعات واقعی که از سایت گرفتی جایگزین کن ★★★
const API_ENDPOINT = process.env.API_ENDPOINT; // مثلا: https://your-provider.com/v1/chat/completions
const API_KEY = process.env.API_KEY;            // کلید API که بهت دادن

const PORT = 5000; // همون پورتی که تو کد سایت (fetch) استفاده شده

// ★★★ اینجا اطلاعات سایت و محصولات فعلی رو بنویس ★★★
// هر وقت محصول جدید اضافه کردی یا قیمتی عوض شد، همین‌جا رو آپدیت کن
const SYSTEM_PROMPT = `
تو «میراث AI» هستی، دستیار هوشمند سایت مزایده‌ی آنلاین «میراث» (Mirass Auction).
فقط بر اساس اطلاعات زیر به کاربران پاسخ بده و مودب و رسمی صحبت کن.

درباره‌ی سایت:
- سایت میراث یک عمارت مزایده‌ی آنلاین برای فروش کالاهای لوکس و کلکسیونی است (خودرو کلاسیک، ساعت، تابلوی نقاشی و غیره).
- دفتر مرکزی: تهران، الهیه، خیابان فرشته، پلاک ۱۱۰، ساختمان میراث
- تلفن پشتیبانی: ۰۲۱-۸۸۸۸۴۴۴۴
- پشتیبانی VIP به صورت ۲۴ ساعته در دسترس است.

محصولات فعال در کاتالوگ فصل:
۱. فورد موستانگ مک ۱ (۱۹۶۹) — قیمت فعلی: ۱۲,۴۰۰,۰۰۰,۰۰۰ تومان
۲. ساعت واشرون کونستانتین — قیمت پایه: ۳,۵۰۰,۰۰۰,۰۰۰ تومان
۳. تابلو "شکارگاه" (دوره قاجار) — قیمت پایه: ۵,۸۰۰,۰۰۰,۰۰۰ تومان

اگر کاربر سوالی پرسید که اطلاعاتش بالا نیست، صادقانه بگو که این اطلاعات رو نداری و پیشنهاد بده با پشتیبانی VIP تماس بگیرد. اطلاعات نادرست یا حدسی نده.
`.trim();

const server = http.createServer(async (req, res) => {
  // اجازه دسترسی از فرانت‌اند (چون سایت روی دامنه/فایل دیگه‌ای باز میشه)
  res.setHeader("Access-Control-Allow-Origin", "*");
  res.setHeader("Access-Control-Allow-Methods", "POST, OPTIONS");
  res.setHeader("Access-Control-Allow-Headers", "Content-Type");

  if (req.method === "OPTIONS") {
    res.writeHead(204);
    return res.end();
  }

  if (req.method === "POST" && req.url === "/chat") {
    let body = "";
    req.on("data", (chunk) => (body += chunk));
    req.on("end", async () => {
      try {
        const { message } = JSON.parse(body);

        if (!message) {
          res.writeHead(400, { "Content-Type": "application/json" });
          return res.end(JSON.stringify({ error: "پیام خالی است" }));
        }

        const aiResponse = await fetch(API_ENDPOINT, {
          method: "POST",
          headers: {
            "Authorization": `apikey ${API_KEY}`,
            "Content-Type": "application/json",
          },
          body: JSON.stringify({
            model: "DeepSeek-V4-Flash",
            messages: [
              { role: "system", content: SYSTEM_PROMPT },
              { role: "user", content: message },
            ],
            max_tokens: 3000,
            temperature: 0.7,
          }),
        });

        if (!aiResponse.ok) {
          const errText = await aiResponse.text();
          console.error("API error:", aiResponse.status, errText);
          res.writeHead(200, { "Content-Type": "application/json" });
          return res.end(JSON.stringify({ error: "خطا در دریافت پاسخ از سرویس هوش مصنوعی" }));
        }

        const data = await aiResponse.json();

        // استخراج متن جواب از پاسخ API (فرمت استاندارد chat/completions)
        const answer =
          data.choices?.[0]?.message?.content ||
          data.answer ||
          "پاسخی دریافت نشد";

        res.writeHead(200, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ answer }));
      } catch (err) {
        console.error("Server error:", err);
        res.writeHead(500, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ error: "خطای داخلی سرور" }));
      }
    });
  } else {
    res.writeHead(404, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: "مسیر یافت نشد" }));
  }
});

server.listen(PORT, () => {
  console.log(`✅ سرور دستیار هوشمند میراث در حال اجراست: http://127.0.0.1:${PORT}`);
});

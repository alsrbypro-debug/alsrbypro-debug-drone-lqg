# ربط Webots بمشروع LQG

## تم إنشاؤه
- العالم: `webots/worlds/lqg_mavic_lab.wbt` (Mavic 2 PRO + عوائق + أشجار + مبنى)
- الـ Controller: `webots/controllers/lqg_quad_controller/lqg_quad_controller.py`
- الجسر: `backend/webots_bridge.py`
- API: `/api/webots/start|stop|command|telemetry|stream`

## التشغيل
1. شغّل Backend:
   ```
   cd backend
   pip install pillow
   python -m uvicorn main:app --host 127.0.0.1 --port 8000
   ```
2. افتح: http://127.0.0.1:8000/simulation.html
3. اختر محرك **Webots 3D** ثم **تشغيل المحاكاة**
4. ستفتح نافذة Webots، ويظهر بث الكاميرا في الواجهة
5. حرّك شريط الارتفاع للتحكم المباشر
6. **إيقاف Webots وحفظ** لتخزين التجربة في قاعدة البيانات

## ملاحظات
- تأكد أن Webots مثبت في `C:\Program Files\Webots`
- المنفذ الداخلي للجسر: `9001`
- إذا لم يظهر البث، تأكد أن الـ Controller متصل (شارة controller connected)

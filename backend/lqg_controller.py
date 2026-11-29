import numpy as np
from scipy.linalg import solve_continuous_are, inv
from drone_model import QuadcopterModel

class LQGController:
    """
    متحكم LQG (Linear Quadratic Gaussian Controller)
    يجمع بين:
    1. LQR (Linear Quadratic Regulator): يحسب إشارة التحكم المثلى u = -K * x
    2. Kalman Filter: يقدر الحالة الصافية x_hat من القياسات المشوشة y
    """
    def __init__(self, drone_model: QuadcopterModel, Q=None, R=None, W=None, V=None):
        """
        تهيئة المتحكم بربطه بالنموذج الرياضي للطائرة وقبول مصفوفات الأوزان
        """
        self.model = drone_model
        self.A, self.B, self.C, self.D = self.model.get_state_space()
        
        self.num_states = self.A.shape[0]  # 12 حالة
        self.num_inputs = self.B.shape[1]  # 4 مدخلات
        self.num_outputs = self.C.shape[0] # 12 قياس

        # مصفوفات الأوزان والضوضاء الافتراضية
        self.Q = Q if Q is not None else np.eye(self.num_states) * 10.0  # عقاب أخطاء الحالات
        self.R = R if R is not None else np.eye(self.num_inputs) * 1.0     # عقاب استهلاك الطاقة
        self.W = W if W is not None else np.eye(self.num_states) * 0.01   # ضوضاء النظام/الرياح
        self.V = V if V is not None else np.eye(self.num_outputs) * 0.1   # ضوضاء الحساسات

        self.K = None  # مصفوفة كسب LQR
        self.L = None  # مصفوفة كسب Kalman

        # حساب المعاملات فور التأسيس
        self.compute_gains()

    def compute_gains(self):
        """
        تطبيق المتطلب 8.2: تشغيل عملية حساب معاملات المتحكم (K و L) 
        مع التحقق من صحة المصفوفات وإظهار رسائل خطأ صريحة عند الإدخال الخاطئ.
        """
        # --- 1. التحقق من أبعاد المصفوفات ---
        if self.Q.shape != (self.num_states, self.num_states):
            raise ValueError(f"خطأ في أبعاد مصفوفة Q: يجب أن تكون بحجم ({self.num_states}, {self.num_states})")
        if self.R.shape != (self.num_inputs, self.num_inputs):
            raise ValueError(f"خطأ في أبعاد مصفوفة R: يجب أن تكون بحجم ({self.num_inputs}, {self.num_inputs})")
        if self.W.shape != (self.num_states, self.num_states):
            raise ValueError(f"خطأ في أبعاد مصفوفة W: يجب أن تكون بحجم ({self.num_states}, {self.num_states})")
        if self.V.shape != (self.num_outputs, self.num_outputs):
            raise ValueError(f"خطأ في أبعاد مصفوفة V: يجب أن تكون بحجم ({self.num_outputs}, {self.num_outputs})")

        try:
            # --- 2. حساب كسب منظم LQR (مصفوفة K) ---
            # حل معادلة ريكاتي الجبرية المستمرة (CARE)
            P_lqr = solve_continuous_are(self.A, self.B, self.Q, self.R)
            self.K = inv(self.R) @ self.B.T @ P_lqr

            # --- 3. حساب كسب مرشح كالمان (مصفوفة L) ---
            # حل معادلة ريكاتي الثنائية لمرشح كالمان
            P_kalman = solve_continuous_are(self.A.T, self.C.T, self.W, self.V)
            self.L = P_kalman @ self.C.T @ inv(self.V)

            return True

        except Exception as e:
            raise ArithmeticError(f"فشل حساب معاملات المتحكم: تحقق من كون المصفوفات موجبة المعرفة. التفاصيل: {str(e)}")

    def update_settings(self, Q=None, R=None, W=None, V=None):
        """تحديث مصفوفات الأوزان وإعادة حساب الكسب تلقائياً"""
        if Q is not None: self.Q = Q
        if R is not None: self.R = R
        if W is not None: self.W = W
        if V is not None: self.V = V
        return self.compute_gains()

    def kalman_filter_step(self, x_hat, u, y_meas, dt):
        """
        خطوة تقدير الحالة لمرشح كالمان المستمر (Euler):
            d(x̂)/dt = A x̂ + B u + L (y - C x̂)
        """
        innovation = y_meas - (self.C @ x_hat)
        dx_hat = self.A @ x_hat + self.B @ u + self.L @ innovation
        return x_hat + dx_hat * dt

    def compute_control_input(self, x_hat, x_ref):
        """حساب إشارة التحكم المثلى LQR: u = -K * (x_hat - x_ref)"""
        error = x_hat - x_ref
        u = -self.K @ error
        return u

# --- اختبار تشغيل الكود وتأكيد معالجة الأخطاء ---
if __name__ == "__main__":
    drone = QuadcopterModel()
    controller = LQGController(drone_model=drone)
    
    print("==========================================")
    print("تم إعداد وحساب متحكم LQG ومرشح كالمان بنجاح!")
    print(f"أبعاد مصفوفة الكسب K (LQR Gain):    {controller.K.shape}")
    print(f"أبعاد مصفوفة الكسب L (Kalman Gain): {controller.L.shape}")
    
    # اختبار معالجة الإدخال الخاطئ (مصفوفة أبعادها غير صحيحة)
    print("\nاختبار إظهار رسالة الخطأ عند إدخال معاملات غير صحيحة:")
    try:
        invalid_Q = np.eye(5)  # أبعاد خاطئة
        controller.update_settings(Q=invalid_Q)
    except Exception as err:
        print(f"تم التقاط الخطأ بنجاح: {err}")
    print("==========================================")
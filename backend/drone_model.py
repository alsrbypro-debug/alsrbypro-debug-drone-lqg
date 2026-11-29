import numpy as np

class QuadcopterModel:
    """
    النموذج الرياضي الخطي للطائرة الرباعية (Quadcopter Linear State-Space Model)
    يمثل حركة الطائرة عند وضعية التحويم (Hover State) بناءً على المعادلة:
        dx/dt = A * x + B * u
            y = C * x + D * u
    """
    def __init__(self, mass: float = 1.2, ixx: float = 0.015, iyy: float = 0.015, izz: float = 0.03, g: float = 9.81):
        """
        تحديد الخصائص الفيزيائية للطائرة:
        :param mass: كتلة الطائرة بالكيلوجرام (m)
        :param ixx: عزم القصور الذاتي حول المحور X (Ixx)
        :param iyy: عزم القصور الذاتي حول المحور Y (Iyy)
        :param izz: عزم القصور الذاتي حول المحور Z (Izz)
        :param g: تسارع الجاذبية الأرضية (9.81 م/ث²)
        """
        self.mass = mass
        self.ixx = ixx
        self.iyy = iyy
        self.izz = izz
        self.g = g

        # بناء مصفوفات النظام عند التأسيس
        self.A, self.B, self.C, self.D = self._build_state_space()

    def _build_state_space(self):
        """
        اشتقاق مصفوفات الفضاء الحركي (State-Space Matrices):
        
        متجه الحالات (12 حالة):
        x = [x, y, z, v_x, v_y, v_z, phi, theta, psi, p, q, r]^T
        - (x, y, z): الموقع المكاني
        - (v_x, v_y, v_z): السرعات الخطية
        - (phi, theta, psi): زوايا الدوران (Roll, Pitch, Yaw)
        - (p, q, r): السرعات الزاوية

        متجه المدخلات (4 مدخلات تحكم):
        u = [u_thrust, u_roll, u_pitch, u_yaw]^T
        """
        # 1. مصفوفة النظام A (حجم 12x12)
        A = np.zeros((12, 12))

        # العلاقة بين الموقع والسرعة (dx/dt = v_x, dy/dt = v_y, dz/dt = v_z)
        A[0, 3] = 1.0  
        A[1, 4] = 1.0  
        A[2, 5] = 1.0  

        # الحركة الخطية الأفقية الناتجة عن ميل الزوايا (عند وضع التوازن)
        A[3, 7] = self.g   # dv_x/dt = g * theta
        A[4, 6] = -self.g  # dv_y/dt = -g * phi

        # العلاقة بين الزوايا والسرعات الزاوية (dphi/dt = p, dtheta/dt = q, dpsi/dt = r)
        A[6, 9] = 1.0   
        A[7, 10] = 1.0  
        A[8, 11] = 1.0  

        # 2. مصفوفة الدخل B (حجم 12x4)
        B = np.zeros((12, 4))
        B[5, 0] = 1.0 / self.mass  # dv_z/dt الناتجة عن محصلة الدفع
        B[9, 1] = 1.0 / self.ixx   # dp/dt الناتجة عن عزم Roll
        B[10, 2] = 1.0 / self.iyy  # dq/dt الناتجة عن عزم Pitch
        B[11, 3] = 1.0 / self.izz  # dr/dt الناتجة عن عزم Yaw

        # 3. مصفوفة القياس C (حجم 12x12) - نفترض قراءة الحالات عبر الحساسات
        C = np.eye(12)

        # 4. مصفوفة التغذية الأمامية D (حجم 12x4)
        D = np.zeros((12, 4))

        return A, B, C, D

    def update_parameters(self, mass: float, ixx: float, iyy: float, izz: float, g: float = None):
        """
        تعديل معاملات النموذج وحساب المصفوفات مجدداً 
        (يلبي متطلب: تعديل معاملات النموذج وحفظ أكثر من نسخة)
        """
        self.mass = mass
        self.ixx = ixx
        self.iyy = iyy
        self.izz = izz
        if g is not None:
            self.g = g
        self.A, self.B, self.C, self.D = self._build_state_space()

    def get_state_space(self):
        """إرجاع مصفوفات النظام A, B, C, D"""
        return self.A, self.B, self.C, self.D

    def to_dict(self):
        """تحويل الخصائص إلى القاموس لتسهيل تخزينها في قاعدة البيانات أو إرسالها لصفحة الويب"""
        return {
            "mass": self.mass,
            "inertia": {
                "ixx": self.ixx,
                "iyy": self.iyy,
                "izz": self.izz
            },
            "gravity": self.g
        }

# --- اختبار تشغيل الكود وتأكيد عدم وجود أخطاء ---
if __name__ == "__main__":
    drone = QuadcopterModel(mass=1.2, ixx=0.015, iyy=0.015, izz=0.03)
    A, B, C, D = drone.get_state_space()
    print("==========================================")
    print("تم بناء النموذج الرياضي للطائرة بنجاح!")
    print(f"أبعاد مصفوفة النظام A: {A.shape}")
    print(f"أبعاد مصفوفة الدخل B:   {B.shape}")
    print("معاملات الطائرة:", drone.to_dict())
    print("==========================================")
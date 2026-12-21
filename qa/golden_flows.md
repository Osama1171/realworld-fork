# المسارات الذهبية (Golden Flows)

المسارات الحرجة في تطبيق RealWorld (Conduit) التي يجب أن تعمل دائماً. يُفحص كل مسار في وضع بعد البناء (Post-Build).

- **الواجهة الخلفية (API)**: المسارات تحت `/api` كما في `apps/api` ومواصفة `api/openapi.yml`. المصادقة بترويسة `Authorization: Token <jwt>`.
- **الواجهة الأمامية**: تطبيق Conduit (المرجع: `apps/demo` واختبارات `apps/e2e-testing-cypress`).
- **الاختبارات الآلية**: `tests/api/golden_flows.spec.ts` و`tests/e2e/smoke.spec.ts`. عمود "الاختبار" أدناه يربط كل خطوة باسم الاختبار.
- **العناوين**: `API_URL` (الافتراضي `http://localhost:3000`، وبوابة QA تشغّل `apps/api` مع قاعدة Postgres مؤقتة عندما لا يكون المتغير مضبوطاً). `BASE_URL` بلا قيمة افتراضية: الواجهة العامة `conduit.realworld.how` لم تعد تعمل، و`apps/demo` يستدعي `api.realworld.io` مباشرة وهو متوقف أيضاً، لذا تُسجَّل اختبارات الواجهة NOT_RUN إلى أن يُضبط `BASE_URL` لواجهة تعمل.

> بيانات الاختبار تُنشأ بأسماء تبدأ بـ `qa-` ويُحذف كل مقال يُنشأ في نهاية الاختبار. لا يوجد في الـ API مسار لحذف مستخدم، فتبقى حسابات `qa-` في قاعدة البيانات.

## 1. التسجيل وتسجيل الدخول

| #   | الخطوة                                                        | النتيجة المتوقعة                                                       | الاختبار                                       |
| --- | ------------------------------------------------------------- | ---------------------------------------------------------------------- | ---------------------------------------------- |
| 1.1 | `POST /api/users` باسم وبريد وكلمة مرور جديدة                 | `201`، وجسم فيه `user.username` و`user.email` و`user.token`            | `register returns a user with a token`         |
| 1.2 | `POST /api/users` بنفس البريد أو الاسم مرة ثانية              | `422`، ورسالة خطأ في `errors`                                          | `register with a taken email is rejected`      |
| 1.3 | `POST /api/users/login` بالبريد وكلمة المرور الصحيحة          | `200`، وتوكن جديد                                                      | `login with valid credentials returns a token` |
| 1.4 | `POST /api/users/login` بكلمة مرور خاطئة                      | `403`، و`errors["email or password"]`، ولا توكن                        | `login with a wrong password is rejected`      |
| 1.5 | `GET /api/user` بالتوكن                                       | `200`، ونفس المستخدم                                                   | `current user is returned for a valid token`   |
| 1.6 | الواجهة: صفحة Sign in، إدخال بريد وكلمة مرور خاطئة ثم Sign in | تبقى الصفحة على Sign in وتظهر رسالة خطأ `email or password is invalid` | `wrong credentials show an error` (e2e)        |

## 2. عرض المقالات

| #   | الخطوة                                    | النتيجة المتوقعة                                                 | الاختبار                                   |
| --- | ----------------------------------------- | ---------------------------------------------------------------- | ------------------------------------------ |
| 2.1 | `GET /api/articles` بدون توكن             | `200`، و`articles` مصفوفة و`articlesCount` رقم                   | `articles list is public`                  |
| 2.2 | `GET /api/articles/:slug` لمقال موجود     | `200`، ونفس العنوان والكاتب                                      | ضمن `article create, read, update, delete` |
| 2.3 | `GET /api/articles/:slug` لمقال غير موجود | `404`                                                            | `unknown article returns 404`              |
| 2.4 | `GET /api/tags`                           | `200`، و`tags` مصفوفة                                            | `tags list is public`                      |
| 2.5 | الواجهة: الصفحة الرئيسية                  | تُفتح بدون أخطاء JavaScript، ويظهر عنوان `conduit` ورابط Sign in | `home page loads` (e2e)                    |

## 3. إنشاء مقال وتعديله وحذفه

| #   | الخطوة                                                | النتيجة المتوقعة                                    | الاختبار                               |
| --- | ----------------------------------------------------- | --------------------------------------------------- | -------------------------------------- |
| 3.1 | `POST /api/articles` بعنوان ووصف ونص ووسوم، مع التوكن | `201`، و`slug`، والكاتب هو المستخدم الحالي          | `article create, read, update, delete` |
| 3.2 | `POST /api/articles` بدون عنوان                       | `422`، و`errors.title`                              | `article without a title is rejected`  |
| 3.3 | `PUT /api/articles/:slug` من الكاتب بعنوان أو نص جديد | `200`، والقيمة الجديدة في الجسم وعند القراءة مجدداً | `article create, read, update, delete` |
| 3.4 | `DELETE /api/articles/:slug` من الكاتب                | نجاح (`2xx`)، ثم `GET` على نفس الـ slug يعطي `404`  | `article create, read, update, delete` |

## 4. الصلاحيات

| #   | الخطوة                                            | النتيجة المتوقعة              | الاختبار                                          |
| --- | ------------------------------------------------- | ----------------------------- | ------------------------------------------------- |
| 4.1 | `GET /api/user` بدون توكن                         | `401`                         | `current user without a token returns 401`        |
| 4.2 | `GET /api/user` بتوكن غير صالح                    | `401`                         | `current user with an invalid token returns 401`  |
| 4.3 | `POST /api/articles` بدون توكن                    | `401`                         | `creating an article without a token returns 401` |
| 4.4 | `PUT /api/articles/:slug` من مستخدم ليس الكاتب    | `403`، والمقال لم يتغير       | `only the author can update or delete an article` |
| 4.5 | `DELETE /api/articles/:slug` من مستخدم ليس الكاتب | `403`، والمقال ما زال موجوداً | `only the author can update or delete an article` |

# Checklist de lanzamiento: plataforma v4

Cada fase cierra con evidencia (salida de las pruebas, capturas) y la aprobación de Diego antes de pasar a la siguiente.

## F1 Fundación (cerrada 2026-10-20)
- [x] `docs/` completo: master prompt, arquitectura, costos, checklist, plan de pruebas e integración de pagos.
- [x] `CLAUDE.md` con la paleta y tipografía v4 y la tabla de ADRs.
- [x] `.github/workflows/ci.yml` y `dependabot.yml` (pendiente: primera corrida en GitHub tras el push).
- [x] Tokens v4 y fuentes Wix Madefor; tema claro.
- [x] Infraestructura de motion: `useMotion`, `Reveal` v2 y botones magnéticos, respetando reduced motion. El cursor personalizado se retiró a petición del owner.
- [x] Fotos curadas (Pexels), aprobadas y descargadas, con créditos en `content/credits.json`.
- [x] `npm run typecheck` y `npm run lint` en verde.

## F2 Rediseño del frontend (cerrada 2026-10-20, aprobada por el owner)
- [x] Home con las 12 secciones del plan (más foto por servicio en el carrusel).
- [x] Páginas interiores: servicios, servicio por slug, proyectos, proyecto por slug, experiencia, academia, contacto y 404.
- [x] Portal con los tokens nuevos y sin regresiones (e2e del editor de cursos).
- [x] Capturas a 390 px y 1440 px, y con `prefers-reduced-motion`.
- [ ] LCP < 2.5 s. Lighthouse 12.8 sobre el build de producción local (2026-10-21, 3 corridas, con el script que inyecta el antivirus bloqueado): escritorio **1.1 s** (score 0.97) ✅; móvil simulado (4G lenta + CPU 4x) **4.9 a 5.3 s** (score 0.58 a 0.68) ❌, con LCP observado de 1.0 a 1.3 s. El LCP es el texto del hero, no la foto; lo que queda es descargar y evaluar JS (GSAP, SplitText, ScrollTrigger). El setup del motion ya espera al tiempo libre (TBT de 1.8 a 2.8 s bajó a 0.4 a 0.7 s). Falta medir producción con PageSpeed Insights desde fuera de la red corporativa (el FortiGate intercepta TLS de codexaiconsulting.com) y, si sigue arriba, cargar GSAP por import dinámico.
- [x] `npm run test:e2e` en verde y sin errores de consola (build de producción).

## F3 Endurecimiento del backend (cerrada 2026-10-20)
- [x] Errores `{error:{codigo,mensaje,detalles,traceId}}` y el BFF adaptado.
- [x] Logs JSON con `traceId` (structlog), encabezado `x-trace-id` en cada respuesta.
- [x] `Idempotency-Key` en `/leads` (pruebas: doble envío y envío simultáneo = 1 fila; otra carga con la misma llave = 409).
- [x] Outbox y worker, con backoff + jitter y DLQ a los 8 intentos (probado).
- [x] `admin_audit` inmutable (pruebas: UPDATE, DELETE y TRUNCATE fallan).
- [x] `/health` con db, storage, latido del worker, backlog y DLQ.
- [x] Rate limit por `x-client-ip` resuelto en el BFF (CF-Connecting-IP o último salto de XFF); uvicorn ya no confía en proxy headers.
- [x] `pytest` en verde (26 pruebas).

## F4 Pagos mock y alumnos (código listo 2026-10-21, falta aprobación del owner)
- [x] Contrato `PaymentProvider`, `MockProvider` y adaptadores de Stripe y Mercado Pago que fallan con `PROVEEDOR_NO_CONFIGURADO` sin llaves (`app/services/payments.py`, probado).
- [x] Migración `0003`: `orders`, `payments_ledger` (inmutable por trigger, incluso TRUNCATE) y `enrollments`; `order_paid` sale por el outbox hacia Loops.
- [x] Cuentas de alumno (`/alumnos/registro`, `/alumnos/login`), separadas del staff: un token de alumno recibe 403 en `/admin`.
- [x] RLS con `FORCE` en las tres tablas; las lecturas del alumno corren con `SET LOCAL ROLE codex_alumno`, así que aplica aunque la API se conecte como superusuario. Prueba SQL: A no ve las órdenes de B (`tests/test_pagos.py`).
- [x] UI: comprar curso (mock), lección desbloqueada y "Mis cursos" (`e2e/academia.spec.ts`). `pytest`: 61 pruebas en verde.
- [ ] En producción `PAYMENT_PROVIDER` se queda vacío (ventas cerradas, se muestra el formulario de interés) hasta tener llaves reales. Nunca `mock`.
- Pendiente para fases futuras: verificación de correo del alumno y recuperación de contraseña de alumnos.

## F5 Infra y salida (D-008: Vercel + Railway)
- [x] Web en Vercel desde `main` (despliegue automático por Git); backend en Railway (`codex-platform`).
- [x] CI completo en verde en GitHub (API, web y e2e) desde 2026-10-21.
- [x] Respaldo nocturno de ambas bases (`pg_dump -Fc`) al bucket privado `codex-backups`, 14 días de retención, y `python -m app.cli restore-test` para probar la restauración.
- [ ] Copia fuera de Railway: definir `BACKUP_S3_ENDPOINT` y sus llaves (Cloudflare R2) para que los respaldos no vivan con el mismo proveedor.
- [ ] Vercel en plan Pro (uso comercial) y alertas de facturación.
- [ ] Monitores de UptimeRobot (`/health` de la API y la home).
- [x] Mercado Pago: `MERCADOPAGO_ACCESS_TOKEN` en Railway (2026-11-02, cuenta DIEGOOLIVERMARTINEZ). Opcional: `MERCADOPAGO_WEBHOOK_SECRET`.
- [ ] Loops: plantillas transaccionales `LOOPS_TX_ALUMNO_RESTABLECER` y `LOOPS_TX_ALUMNO_VERIFICAR` (variables `nombre`, `enlace`). Los correos del portal de clientes ya no usan Loops: van por Gmail SMTP.
- [ ] **Pendiente del owner:** `SMTP_PASSWORD` en Railway (`api`), una contraseña de aplicación de Google para codexai.consulting@gmail.com (requiere verificación en dos pasos). Sin ella no sale ningún correo: comprobante de pago, acceso al panel, reuniones, avances ni leads. Mientras tanto, el pedido pagado tiene el botón "Link de acceso" en `/portal/pedidos`.
- [ ] **Pendiente del owner:** `ANTHROPIC_API_KEY` en Railway (`api`). Sin ella el agente de avances (`/portal/avances`) no redacta borradores y responde "El agente no pudo redactar".
- [ ] Publicar el portal v5.1, en este orden: (1) `SMTP_PASSWORD` en Railway; (2) desplegar la API (aplica las migraciones c0003 a c0005); (3) mezclar a `main`, que publica la web. La web nueva necesita la API nueva: al revés, el panel de clientes falla. Luego hacer un pedido real de $10 MXN, confirmar que el panel lo marca como pagado y reembolsarlo para ver que deja de contar.

## Fases futuras (aprobadas por el owner el 2026-10-21)
- [x] Pagos reales: Mercado Pago (Checkout Pro), falta solo el token en Railway.
- [x] MFA (TOTP) para el staff: Portal, Seguridad. Recuperación: `python -m app.cli reset-mfa <correo>`.
- [x] Alumnos: verificación de correo y recuperación de contraseña.
- [ ] WAL archiving (RPO de 1 h): requiere Postgres propio o el plan de Railway con backups gestionados; hoy el RPO es de 24 h (respaldo nocturno).
- [ ] App móvil y testimonios verificados: dependen de contenido real del cliente.

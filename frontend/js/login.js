// ─── DEMO LOGIN (NO REAL AUTHENTICATION) ────────
function doDemoLogin() {
  const btn = document.getElementById("loginBtn");
  if (!btn) return;
  btn.disabled = true;
  btn.textContent = "⟳  STARTING DEMO...";
  setTimeout(startDemoBoot, 350);
}

const loginBtn = document.getElementById("loginBtn");
if (loginBtn) {
  loginBtn.addEventListener("click", doDemoLogin);
}

// ─── SIMULATION BOOT SEQUENCE ───────────────────
const BOOT_STEPS = [
  { label: "DEMO OPERATOR PROFILE", ms: 450 },
  { label: "GRID ENVIRONMENT SETUP", ms: 550 },
  { label: "Q-LEARNING ENGINE INIT", ms: 500 },
  { label: "BOUSTROPHEDON & A* PLANNERS", ms: 550 },
  { label: "TELEMETRY & CANVAS READY", ms: 450 }
];

function startDemoBoot() {
  document.querySelector(".main-wrap").style.display = "none";
  const scr = document.getElementById("authScreen");
  scr.style.display = "flex";
  document.getElementById("authSteps").innerHTML = BOOT_STEPS.map((s, i) => `
    <div class="auth-step">
      <span class="step-check" id="chk${i}">○</span>
      <div class="step-track"><div class="step-fill" id="fill${i}"></div></div>
      <span style="min-width:210px;font-size:7px;letter-spacing:1px;">${s.label}</span>
    </div>`).join("");

  let delay = 0;
  BOOT_STEPS.forEach((s, i) => {
    setTimeout(() => {
      document.getElementById("authStatus").textContent = "LOADING: " + s.label + "...";
      const f = document.getElementById("fill" + i);
      f.style.transition = `width ${s.ms * 0.82}ms ease`;
      f.style.width = "100%";
      setTimeout(() => {
        const c = document.getElementById("chk" + i);
        c.textContent = "✓";
        c.classList.add("done");
        if (i === BOOT_STEPS.length - 1) {
          setTimeout(() => {
            document.getElementById("authStatus").textContent = "✓ DEMO OPERATOR READY — ENTERING SIMULATION";
          }, 180);
          setTimeout(startSplash, 750);
        }
      }, s.ms * 0.88);
    }, delay);
    delay += s.ms;
  });
}

// ─── SPLASH ─────────────────────────────────────
const SPLASH_MSGS = [
  "LOADING SIMULATION MODULES...",
  "INITIALISING Q-LEARNING ENGINE...",
  "PREPARING COVERAGE GRID...",
  "LOADING A* & BOUSTROPHEDON PLANNERS...",
  "CALIBRATING SENSOR SIMULATION...",
  "SIMULATION READY — ENTERING OPERATOR VIEW"
];

function startSplash() {
  document.getElementById("authScreen").style.display = "none";
  const scr = document.getElementById("splashScreen");
  scr.style.display = "flex";
  setTimeout(() => { document.getElementById("splashBar").style.width = "100%"; }, 80);
  let mi = 0;
  const mt = setInterval(() => {
    document.getElementById("splashMsg").textContent = SPLASH_MSGS[Math.min(mi++, SPLASH_MSGS.length - 1)];
  }, 550);
  let cd = 3;
  document.getElementById("splashCd").textContent = cd;
  const ct = setInterval(() => {
    cd--;
    document.getElementById("splashCd").textContent = cd > 0 ? cd : "";
    if (cd <= 0) clearInterval(ct);
  }, 1000);
  setTimeout(() => {
    clearInterval(mt);
    scr.style.transition = "opacity .6s";
    scr.style.opacity = "0";
    setTimeout(() => { window.location.href = "garuda_ops.html"; }, 650);
  }, 3200);
}

// ─── PARTICLES ──────────────────────────────────
const canvas = document.getElementById("bgCanvas");
const ctx = canvas.getContext("2d");
canvas.width = window.innerWidth;
canvas.height = window.innerHeight;
const particles = Array.from({ length: 70 }, () => ({
  x: Math.random() * canvas.width,
  y: Math.random() * canvas.height,
  vx: (Math.random() - .5) * .33,
  vy: (Math.random() - .5) * .33,
  r: Math.random() * 1.4 + .4,
  a: Math.random() * .35 + .08,
  c: Math.random() > .5 ? "0,255,140" : "0,212,255"
}));
function animParticles() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  particles.forEach(p => {
    p.x += p.vx;
    p.y += p.vy;
    if (p.x < 0) p.x = canvas.width;
    if (p.x > canvas.width) p.x = 0;
    if (p.y < 0) p.y = canvas.height;
    if (p.y > canvas.height) p.y = 0;
    ctx.beginPath();
    ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
    ctx.fillStyle = `rgba(${p.c},${p.a})`;
    ctx.fill();
  });
  for (let i = 0; i < particles.length; i++) {
    for (let j = i + 1; j < particles.length; j++) {
      const dx = particles[i].x - particles[j].x;
      const dy = particles[i].y - particles[j].y;
      const d = Math.sqrt(dx * dx + dy * dy);
      if (d < 90) {
        ctx.beginPath();
        ctx.moveTo(particles[i].x, particles[i].y);
        ctx.lineTo(particles[j].x, particles[j].y);
        ctx.strokeStyle = `rgba(0,212,255,${.07 * (1 - d / 90)})`;
        ctx.lineWidth = .5;
        ctx.stroke();
      }
    }
  }
  requestAnimationFrame(animParticles);
}
animParticles();

// ─── CLOCK / TICKER ─────────────────────────────
const TICKER_TEXT = "◈ GARUDA-OPS MISSION CONTROL (SIMULATION) ◈ DEMO ONLY — NO REAL ACCOUNTS OR DATA ◈ AUTONOMOUS CROP & AREA COVERAGE SIMULATION ◈ Q-LEARNING ACTIVE ◈ FOG OF WAR ENGAGED ◈ BOUSTROPHEDON PATH PLANNING ◈ A* ROUTING ◈ ";
document.getElementById("tickerText").textContent = TICKER_TEXT + TICKER_TEXT;
function updateTime() {
  const n = new Date();
  document.getElementById("topClock").textContent = n.toLocaleTimeString("en", { hour12: false });
  document.getElementById("botDate").textContent = n.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }).toUpperCase();
}
updateTime();
setInterval(updateTime, 1000);

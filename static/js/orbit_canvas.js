/* ==========================================================================
   ORBIT 3.0 INTERACTIVE COSMIC CANVAS ENGINE (HiDPI + Reduced Motion Aware)
   ========================================================================== */

(function () {
    const canvas = document.getElementById('orbit-canvas');
    if (!canvas) return;

    const ctx = canvas.getContext('2d');
    const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let width = 0;
    let height = 0;
    let particles = [];
    let rafId = null;
    let mouse = { x: null, y: null, radius: 140 };

    function resize() {
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        width = window.innerWidth;
        height = window.innerHeight;
        canvas.width = Math.floor(width * dpr);
        canvas.height = Math.floor(height * dpr);
        canvas.style.width = `${width}px`;
        canvas.style.height = `${height}px`;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        initParticles();
    }

    window.addEventListener('resize', resize, { passive: true });
    window.addEventListener('mousemove', (e) => {
        mouse.x = e.clientX;
        mouse.y = e.clientY;
    }, { passive: true });
    window.addEventListener('mouseleave', () => {
        mouse.x = null;
        mouse.y = null;
    });

    class Particle {
        constructor() {
            this.x = Math.random() * width;
            this.y = Math.random() * height;
            this.size = Math.random() * 2 + 0.5;
            this.speedX = (Math.random() - 0.5) * 0.35;
            this.speedY = (Math.random() - 0.5) * 0.35;
            this.color = Math.random() > 0.4 ? '#00F0FF' : (Math.random() > 0.5 ? '#7000FF' : '#FF007A');
            this.alpha = Math.random() * 0.65 + 0.2;
        }

        draw() {
            ctx.globalAlpha = this.alpha;
            ctx.fillStyle = this.color;
            ctx.beginPath();
            ctx.arc(this.x, this.y, this.size, 0, Math.PI * 2);
            ctx.fill();
        }

        update() {
            this.x += this.speedX;
            this.y += this.speedY;
            if (this.x < 0 || this.x > width) this.speedX *= -1;
            if (this.y < 0 || this.y > height) this.speedY *= -1;

            if (mouse.x !== null) {
                const dx = mouse.x - this.x;
                const dy = mouse.y - this.y;
                const distSq = dx * dx + dy * dy;
                if (distSq < mouse.radius * mouse.radius && distSq > 1) {
                    const dist = Math.sqrt(distSq);
                    const force = (mouse.radius - dist) / mouse.radius;
                    this.x -= (dx / dist) * force * 2.5;
                    this.y -= (dy / dist) * force * 2.5;
                }
            }
        }
    }

    function initParticles() {
        particles = [];
        const count = Math.min(Math.floor((width * height) / 14000), 100);
        for (let i = 0; i < count; i++) particles.push(new Particle());
    }

    let angle = 0;
    function renderFrame() {
        ctx.clearRect(0, 0, width, height);

        ctx.save();
        ctx.translate(width / 2, height / 3);
        ctx.rotate(angle);
        ctx.strokeStyle = 'rgba(0, 240, 255, 0.08)';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        ctx.ellipse(0, 0, 320, 180, 0, 0, Math.PI * 2);
        ctx.stroke();

        ctx.strokeStyle = 'rgba(112, 0, 255, 0.06)';
        ctx.beginPath();
        ctx.ellipse(0, 0, 480, 260, 0.5, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();

        for (let i = 0; i < particles.length; i++) {
            if (!reducedMotion) particles[i].update();
            particles[i].draw();
        }
        ctx.globalAlpha = 1;
        angle += 0.0008;
    }

    function animate() {
        if (document.hidden) {
            rafId = null;
            return;
        }
        renderFrame();
        if (!reducedMotion) rafId = requestAnimationFrame(animate);
    }

    document.addEventListener('visibilitychange', () => {
        if (!document.hidden && !reducedMotion && rafId === null) {
            rafId = requestAnimationFrame(animate);
        }
    });

    resize();
    animate();
})();

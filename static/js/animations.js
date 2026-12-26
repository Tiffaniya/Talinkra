/* ==========================================================================
   Talinkra Motion Layer (GSAP + ScrollTrigger + Subtle 3D Tilt)
   Lightweight SaaS motion that respects prefers-reduced-motion and never
   delays above-the-fold rendering.
   ========================================================================== */

(() => {
    'use strict';

    const initCardTilt = () => {
        const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        const canHover = window.matchMedia('(hover: hover) and (pointer: fine)').matches;
        if (prefersReducedMotion || !canHover) return;

        document.querySelectorAll('[data-tl-tilt]').forEach((card) => {
            const maxTilt = parseFloat(card.getAttribute('data-tl-tilt-max') || '2.5');
            card.addEventListener('mousemove', (event) => {
                const rect = card.getBoundingClientRect();
                if (!rect.width || !rect.height) return;
                const x = (event.clientX - rect.left) / rect.width - 0.5;
                const y = (event.clientY - rect.top) / rect.height - 0.5;
                const rotateY = (x * maxTilt * 2).toFixed(2);
                const rotateX = (-y * maxTilt * 2).toFixed(2);
                card.style.transform = `perspective(900px) rotateX(${rotateX}deg) rotateY(${rotateY}deg) translateY(-3px)`;
            });
            card.addEventListener('mouseleave', () => {
                card.style.transform = '';
            });
        });
    };

    const initAnimations = () => {
        const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (prefersReducedMotion) return;
        if (typeof window.gsap === 'undefined') return;

        const { gsap } = window;
        const hasScrollTrigger = typeof window.ScrollTrigger !== 'undefined';
        if (hasScrollTrigger) {
            gsap.registerPlugin(window.ScrollTrigger);
        }

        // 1. Hero entrance (transform only so above-the-fold content is immediately visible)
        const heroItems = document.querySelectorAll('[data-tl-hero-reveal]');
        if (heroItems.length > 0) {
            gsap.from(heroItems, {
                y: 16,
                duration: 0.55,
                stagger: 0.08,
                ease: 'power2.out',
                clearProps: 'transform',
            });
        }

        // 2. Hero visual + floating glass cards
        const heroVisual = document.querySelector('[data-tl-hero-visual]');
        if (heroVisual) {
            gsap.from(heroVisual, {
                y: 18,
                scale: 0.98,
                duration: 0.65,
                delay: 0.1,
                ease: 'power2.out',
                clearProps: 'transform',
            });
        }

        const floatingBadges = document.querySelectorAll('[data-tl-float]');
        if (floatingBadges.length > 0) {
            gsap.to(floatingBadges, {
                y: -6,
                duration: 2.8,
                repeat: -1,
                yoyo: true,
                ease: 'sine.inOut',
                stagger: 0.5,
            });
        }

        if (!hasScrollTrigger) return;

        // 3. Scroll-triggered section reveals
        document.querySelectorAll('[data-tl-reveal]').forEach((el) => {
            gsap.from(el, {
                opacity: 0,
                y: 20,
                duration: 0.55,
                ease: 'power2.out',
                clearProps: 'opacity,transform',
                scrollTrigger: {
                    trigger: el,
                    start: 'top 90%',
                    once: true,
                },
            });
        });

        // 4. Staggered category, job, company, and feature cards
        document.querySelectorAll('[data-tl-stagger-group]').forEach((group) => {
            const items = group.querySelectorAll('[data-tl-stagger-item]');
            if (items.length === 0) return;

            gsap.from(items, {
                opacity: 0,
                y: 18,
                duration: 0.48,
                stagger: 0.06,
                ease: 'power2.out',
                clearProps: 'opacity,transform',
                scrollTrigger: {
                    trigger: group,
                    start: 'top 88%',
                    once: true,
                },
            });
        });

        // 5. Statistics count-up when visible
        document.querySelectorAll('[data-tl-countup]').forEach((el) => {
            const target = parseInt(el.getAttribute('data-tl-countup') || '0', 10);
            if (!Number.isFinite(target) || target <= 0) {
                el.textContent = '0';
                return;
            }

            const counter = { value: 0 };
            gsap.to(counter, {
                value: target,
                duration: 1.05,
                ease: 'power2.out',
                scrollTrigger: {
                    trigger: el,
                    start: 'top 92%',
                    once: true,
                },
                onUpdate: () => {
                    el.textContent = Math.round(counter.value).toLocaleString();
                },
            });
        });

        // 6. How Talinkra Works timeline reveal
        document.querySelectorAll('[data-tl-timeline]').forEach((timeline) => {
            const steps = timeline.querySelectorAll('[data-tl-timeline-step]');
            if (steps.length === 0) return;

            gsap.from(steps, {
                opacity: 0,
                x: -14,
                duration: 0.45,
                stagger: 0.12,
                ease: 'power2.out',
                clearProps: 'opacity,transform',
                scrollTrigger: {
                    trigger: timeline,
                    start: 'top 86%',
                    once: true,
                },
            });
        });

        // 7. Subtle CTA ambient glow drift
        const ctaGlows = document.querySelectorAll('[data-tl-cta-glow]');
        if (ctaGlows.length > 0) {
            gsap.to(ctaGlows, {
                x: 18,
                y: -12,
                duration: 6,
                repeat: -1,
                yoyo: true,
                ease: 'sine.inOut',
                stagger: 0.8,
            });
        }
    };

    document.addEventListener('DOMContentLoaded', () => {
        initAnimations();
        initCardTilt();
    });
})();

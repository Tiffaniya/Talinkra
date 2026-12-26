/* ==========================================================================
   Talinkra Candidate Dashboard Script (ES6 + GSAP)
   Mobile sidebar toggle, GSAP entrance & progress animations, form helpers.
   ========================================================================== */

(() => {
    'use strict';

    const initMobileSidebar = () => {
        const sidebar = document.querySelector('[data-tl-sidebar]');
        const backdrop = document.querySelector('[data-tl-sidebar-backdrop]');
        const openBtn = document.querySelector('[data-tl-sidebar-open]');
        const closeBtn = document.querySelector('[data-tl-sidebar-close]');
        if (!sidebar) return;

        const setOpen = (isOpen) => {
            sidebar.classList.toggle('is-open', isOpen);
            if (backdrop) {
                backdrop.classList.toggle('is-open', isOpen);
            }
            if (openBtn) {
                openBtn.setAttribute('aria-expanded', String(isOpen));
            }
            document.body.style.overflow = isOpen ? 'hidden' : '';
        };

        if (openBtn) {
            openBtn.addEventListener('click', () => setOpen(true));
        }
        if (closeBtn) {
            closeBtn.addEventListener('click', () => setOpen(false));
        }
        if (backdrop) {
            backdrop.addEventListener('click', () => setOpen(false));
        }
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && sidebar.classList.contains('is-open')) {
                setOpen(false);
            }
        });
    };

    const initExperienceCurrentToggle = () => {
        const currentCheckboxes = document.querySelectorAll('[data-tl-current-role]');
        currentCheckboxes.forEach((checkbox) => {
            const form = checkbox.closest('form');
            const endDateInput = form ? form.querySelector('input[name="end_date"]') : null;
            if (!endDateInput) return;

            const syncState = () => {
                if (checkbox.checked) {
                    endDateInput.value = '';
                    endDateInput.disabled = true;
                } else {
                    endDateInput.disabled = false;
                }
            };

            syncState();
            checkbox.addEventListener('change', syncState);
        });
    };

    const initApplyResumeChoice = () => {
        const radios = document.querySelectorAll('input[name="resume_choice"]');
        const fileWrap = document.querySelector('[data-tl-upload-resume-wrap]');
        if (radios.length === 0 || !fileWrap) return;

        const syncVisibility = () => {
            const selected = document.querySelector('input[name="resume_choice"]:checked');
            const showUpload = selected && selected.value === 'upload';
            fileWrap.style.display = showUpload ? '' : 'none';
        };

        syncVisibility();
        radios.forEach((radio) => radio.addEventListener('change', syncVisibility));
    };

    const initDashboardAnimations = () => {
        const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        const progressBars = document.querySelectorAll('[data-tl-progress]');

        // Set final progress width immediately if reduced motion or GSAP missing
        if (prefersReducedMotion || typeof window.gsap === 'undefined') {
            progressBars.forEach((bar) => {
                const target = bar.getAttribute('data-tl-progress') || '0';
                bar.style.width = `${target}%`;
            });
            return;
        }

        const { gsap } = window;

        // 1. Desktop sidebar link subtle entrance
        if (window.innerWidth >= 992) {
            const navItems = document.querySelectorAll('[data-tl-sidebar-item]');
            if (navItems.length > 0) {
                gsap.from(navItems, {
                    x: -10,
                    opacity: 0,
                    duration: 0.35,
                    stagger: 0.03,
                    ease: 'power2.out',
                    clearProps: 'opacity,transform',
                });
            }
        }

        // 2. Dashboard cards fade-up
        const dashCards = document.querySelectorAll('[data-tl-dash-card]');
        if (dashCards.length > 0) {
            gsap.from(dashCards, {
                y: 14,
                opacity: 0,
                duration: 0.4,
                stagger: 0.05,
                ease: 'power2.out',
                clearProps: 'opacity,transform',
            });
        }

        // 3. Form container entrance
        const formCards = document.querySelectorAll('[data-tl-form-enter]');
        if (formCards.length > 0) {
            gsap.from(formCards, {
                y: 12,
                opacity: 0,
                duration: 0.38,
                ease: 'power2.out',
                clearProps: 'opacity,transform',
            });
        }

        // 4. Statistics count-up
        document.querySelectorAll('[data-tl-dash-count]').forEach((el) => {
            const target = parseInt(el.getAttribute('data-tl-dash-count') || '0', 10);
            if (!Number.isFinite(target) || target <= 0) {
                el.textContent = '0';
                return;
            }
            const counter = { value: 0 };
            gsap.to(counter, {
                value: target,
                duration: 0.85,
                ease: 'power2.out',
                onUpdate: () => {
                    el.textContent = Math.round(counter.value).toLocaleString();
                },
            });
        });

        // 5. Profile completion progress bar animation
        progressBars.forEach((bar) => {
            const target = parseInt(bar.getAttribute('data-tl-progress') || '0', 10);
            gsap.to(bar, {
                width: `${Math.max(0, Math.min(100, target))}%`,
                duration: 0.8,
                delay: 0.1,
                ease: 'power2.out',
            });
        });
    };

    document.addEventListener('DOMContentLoaded', () => {
        initMobileSidebar();
        initExperienceCurrentToggle();
        initApplyResumeChoice();
        initDashboardAnimations();
    });
})();

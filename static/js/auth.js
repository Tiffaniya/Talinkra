/* ==========================================================================
   Talinkra Authentication UI Script (ES6)
   Handles accessible password visibility toggles, role switching, and entrance motion.
   ========================================================================== */

(() => {
    'use strict';

    const initPasswordToggles = () => {
        const toggles = document.querySelectorAll('[data-tl-password-toggle]');
        toggles.forEach((button) => {
            const targetSelector = button.getAttribute('data-target');
            const input = targetSelector ? document.querySelector(targetSelector) : null;
            if (!input) return;

            button.addEventListener('click', () => {
                const isMasked = input.getAttribute('type') === 'password';
                input.setAttribute('type', isMasked ? 'text' : 'password');
                button.setAttribute('aria-pressed', String(isMasked));

                const icon = button.querySelector('i');
                if (icon) {
                    icon.classList.toggle('bi-eye', !isMasked);
                    icon.classList.toggle('bi-eye-slash', isMasked);
                }

                const srLabel = button.querySelector('.visually-hidden');
                if (srLabel) {
                    srLabel.textContent = isMasked ? 'Hide password' : 'Show password';
                }
            });
        });
    };

    const initRoleSwitcher = () => {
        const tabs = document.querySelectorAll('[data-tl-role-tab]');
        const panels = document.querySelectorAll('[data-tl-role-panel]');
        if (tabs.length === 0 || panels.length === 0) return;

        const activateRole = (role) => {
            tabs.forEach((tab) => {
                const isSelected = tab.getAttribute('data-tl-role-tab') === role;
                tab.classList.toggle('is-active', isSelected);
                tab.setAttribute('aria-selected', String(isSelected));
            });

            panels.forEach((panel) => {
                const isSelected = panel.getAttribute('data-tl-role-panel') === role;
                panel.hidden = !isSelected;
            });

            if (window.history && typeof window.history.replaceState === 'function') {
                const url = new URL(window.location.href);
                url.searchParams.set('role', role);
                window.history.replaceState({}, '', url.toString());
            }
        };

        tabs.forEach((tab) => {
            tab.addEventListener('click', (event) => {
                const role = tab.getAttribute('data-tl-role-tab');
                if (!role) return;
                event.preventDefault();
                activateRole(role);
            });
        });
    };

    const initAuthMotion = () => {
        const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (prefersReducedMotion || typeof window.gsap === 'undefined') return;

        const authCards = document.querySelectorAll('[data-tl-auth-enter]');
        if (authCards.length > 0) {
            window.gsap.from(authCards, {
                y: 18,
                opacity: 0,
                duration: 0.45,
                ease: 'power2.out',
                clearProps: 'opacity,transform',
            });
        }
    };

    document.addEventListener('DOMContentLoaded', () => {
        initPasswordToggles();
        initRoleSwitcher();
        initAuthMotion();
    });
})();

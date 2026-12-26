/* ==========================================================================
   Talinkra Core UI Script (ES6)
   Handles sticky navbar scroll state and global UI helpers.
   ========================================================================== */

(() => {
    'use strict';

    const initStickyNavbar = () => {
        const navbar = document.querySelector('[data-tl-navbar]');
        if (!navbar) return;

        const updateScrollState = () => {
            if (window.scrollY > 12) {
                navbar.classList.add('is-scrolled');
            } else {
                navbar.classList.remove('is-scrolled');
            }
        };

        updateScrollState();
        window.addEventListener('scroll', updateScrollState, { passive: true });
    };

    const initSmoothAnchorScroll = () => {
        const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        const anchorLinks = document.querySelectorAll('a[href^="#"]:not([href="#"])');

        anchorLinks.forEach((link) => {
            link.addEventListener('click', (event) => {
                const targetId = link.getAttribute('href');
                const target = targetId ? document.querySelector(targetId) : null;
                if (!target) return;

                event.preventDefault();
                target.scrollIntoView({
                    behavior: prefersReducedMotion ? 'auto' : 'smooth',
                    block: 'start',
                });
            });
        });
    };

    document.addEventListener('DOMContentLoaded', () => {
        initStickyNavbar();
        initSmoothAnchorScroll();
    });
})();

/* ==========================================================================
   Talinkra Job Search Progressive Enhancement (ES6)
   Keeps search URLs clean by omitting empty parameters on submission.
   ========================================================================== */

(() => {
    'use strict';

    const initCleanSearchForm = () => {
        const forms = document.querySelectorAll('[data-tl-search-form]');
        forms.forEach((form) => {
            form.addEventListener('submit', () => {
                const inputs = form.querySelectorAll('input[name], select[name]');
                inputs.forEach((field) => {
                    if (!field.value || !field.value.trim()) {
                        field.disabled = true;
                        window.setTimeout(() => {
                            field.disabled = false;
                        }, 100);
                    }
                });
            });
        });
    };

    document.addEventListener('DOMContentLoaded', initCleanSearchForm);
})();

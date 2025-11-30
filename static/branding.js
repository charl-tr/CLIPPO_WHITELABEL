/**
 * Script de branding dynamique pour CLIPPO White Label
 * 
 * Ce script charge la configuration de branding depuis l'API et l'applique
 * automatiquement à la page HTML.
 */

let brandingConfig = null;

/**
 * Charge la configuration de branding depuis l'API
 */
async function loadBranding() {
    try {
        const response = await fetch('/api/branding');
        if (!response.ok) {
            throw new Error(`HTTP error! status: ${response.status}`);
        }
        brandingConfig = await response.json();
        applyBranding();
    } catch (error) {
        console.warn('⚠️ Impossible de charger le branding, utilisation des valeurs par défaut:', error);
        // Valeurs par défaut en cas d'erreur
        brandingConfig = {
            app_name: "CLIPPO",
            company_name: "CLIPPO",
            tagline: "Assistant intelligent",
            description: "Transformez vos vidéos YouTube en base de connaissances intelligente",
            colors: {
                primary: "#007AFF",
                primary_dark: "#0051D5",
                primary_light: "rgba(0, 122, 255, 0.1)",
            },
            logo: {
                url: null,
                text: "CLIPPO",
            },
            favicon_url: null,
        };
        applyBranding();
    }
}

/**
 * Applique le branding à la page
 */
function applyBranding() {
    if (!brandingConfig) return;

    // 1. Mettre à jour le titre de la page
    const titleElement = document.querySelector('title');
    if (titleElement) {
        const currentTitle = titleElement.textContent;
        // Remplace "Ovirank" ou autres noms par le nom de l'app
        titleElement.textContent = currentTitle
            .replace(/Ovirank/gi, brandingConfig.app_name)
            .replace(/CLIPPO/gi, brandingConfig.app_name);
    }

    // 2. Appliquer les couleurs CSS
    const root = document.documentElement;
    root.style.setProperty('--primary-color', brandingConfig.colors.primary);
    root.style.setProperty('--primary-color-dark', brandingConfig.colors.primary_dark);
    root.style.setProperty('--primary-color-light', brandingConfig.colors.primary_light);
    
    // Appliquer aussi les couleurs dans les styles inline si nécessaire
    const primaryColor = brandingConfig.colors.primary;
    const primaryColorDark = brandingConfig.colors.primary_dark;
    
    // Mettre à jour les éléments avec des couleurs hardcodées
    document.querySelectorAll('[style*="#007AFF"], [style*="#0051D5"]').forEach(el => {
        const style = el.getAttribute('style') || '';
        el.setAttribute('style', style
            .replace(/#007AFF/g, primaryColor)
            .replace(/#0051D5/g, primaryColorDark)
        );
    });

    // 3. Mettre à jour le logo
    const logoContainers = document.querySelectorAll('[data-branding="logo"]');
    logoContainers.forEach(container => {
        if (brandingConfig.logo.url) {
            const img = document.createElement('img');
            img.src = brandingConfig.logo.url;
            img.alt = brandingConfig.app_name;
            img.className = 'branding-logo';
            container.innerHTML = '';
            container.appendChild(img);
        } else {
            container.textContent = brandingConfig.logo.text || brandingConfig.app_name;
        }
    });

    // 4. Mettre à jour le nom de l'application dans les headers
    const appNameElements = document.querySelectorAll('[data-branding="app-name"]');
    appNameElements.forEach(el => {
        el.textContent = brandingConfig.app_name;
    });

    // 5. Mettre à jour le tagline
    const taglineElements = document.querySelectorAll('[data-branding="tagline"]');
    taglineElements.forEach(el => {
        el.textContent = brandingConfig.tagline;
    });

    // 6. Mettre à jour la description
    const descriptionElements = document.querySelectorAll('[data-branding="description"]');
    descriptionElements.forEach(el => {
        el.textContent = brandingConfig.description;
    });

    // 7. Mettre à jour le favicon
    if (brandingConfig.favicon_url) {
        let favicon = document.querySelector('link[rel="icon"]');
        if (!favicon) {
            favicon = document.createElement('link');
            favicon.rel = 'icon';
            document.head.appendChild(favicon);
        }
        favicon.href = brandingConfig.favicon_url;
    }

    // 8. Remplacer les occurrences de "Ovirank" dans le texte
    const walker = document.createTreeWalker(
        document.body,
        NodeFilter.SHOW_TEXT,
        null,
        false
    );

    const textNodes = [];
    let node;
    while (node = walker.nextNode()) {
        if (node.textContent.includes('Ovirank') || node.textContent.includes('ovirank')) {
            textNodes.push(node);
        }
    }

    textNodes.forEach(textNode => {
        textNode.textContent = textNode.textContent
            .replace(/Ovirank/gi, brandingConfig.app_name);
    });

    // 9. Mettre à jour les classes CSS avec les couleurs
    updateColorClasses(primaryColor, primaryColorDark);
}

/**
 * Met à jour les classes CSS qui utilisent les couleurs primaires
 */
function updateColorClasses(primaryColor, primaryColorDark) {
    // Mettre à jour les gradients
    document.querySelectorAll('.bg-gradient-to-br').forEach(el => {
        const style = el.getAttribute('style') || '';
        if (style.includes('from-[#007AFF]') || style.includes('to-[#0051D5]')) {
            el.setAttribute('style', style
                .replace(/from-\[#007AFF\]/g, `from-[${primaryColor}]`)
                .replace(/to-\[#0051D5\]/g, `to-[${primaryColorDark}]`)
            );
        }
    });
}

// Charger le branding au chargement de la page
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', loadBranding);
} else {
    loadBranding();
}

// Exporter pour utilisation dans d'autres scripts
window.brandingConfig = brandingConfig;
window.loadBranding = loadBranding;
window.applyBranding = applyBranding;


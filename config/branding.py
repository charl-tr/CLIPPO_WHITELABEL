"""
Configuration de branding pour CLIPPO (White Label)

Ce module permet de configurer tous les éléments de branding de l'application
sans modifier le code source. Toutes les valeurs peuvent être surchargées
via des variables d'environnement.
"""

import os
from typing import Dict, Optional
from pathlib import Path

# Load .env file if it exists
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


class BrandingConfig:
    """Configuration centralisée du branding pour CLIPPO"""
    
    # ========== NOM ET IDENTITÉ ==========
    # Nom de l'application (utilisé dans les titres, headers, etc.)
    APP_NAME: str = os.getenv("BRANDING_APP_NAME", "CLIPPO")
    
    # Nom complet de l'entreprise/organisation
    COMPANY_NAME: str = os.getenv("BRANDING_COMPANY_NAME", "CLIPPO")
    
    # Tagline/slogan (sous-titre)
    TAGLINE: str = os.getenv("BRANDING_TAGLINE", "Assistant intelligent")
    
    # Description de l'application
    DESCRIPTION: str = os.getenv(
        "BRANDING_DESCRIPTION",
        "Transformez vos vidéos YouTube en base de connaissances intelligente"
    )
    
    # ========== COULEURS ==========
    # Couleur primaire (utilisée pour les boutons, liens, accents)
    PRIMARY_COLOR: str = os.getenv("BRANDING_PRIMARY_COLOR", "#007AFF")
    
    # Couleur primaire foncée (hover states, etc.)
    PRIMARY_COLOR_DARK: str = os.getenv("BRANDING_PRIMARY_COLOR_DARK", "#0051D5")
    
    # Couleur primaire claire (backgrounds, etc.)
    PRIMARY_COLOR_LIGHT: str = os.getenv("BRANDING_PRIMARY_COLOR_LIGHT", "rgba(0, 122, 255, 0.1)")
    
    # ========== LOGO ET ASSETS ==========
    # URL du logo (peut être un chemin relatif ou une URL complète)
    LOGO_URL: Optional[str] = os.getenv("BRANDING_LOGO_URL", None)
    
    # Texte du logo si pas d'image (utilisé comme fallback)
    LOGO_TEXT: str = os.getenv("BRANDING_LOGO_TEXT", APP_NAME)
    
    # Favicon URL
    FAVICON_URL: Optional[str] = os.getenv("BRANDING_FAVICON_URL", None)
    
    # ========== BASE DE DONNÉES ==========
    # Nom de la table des vidéos dans Supabase
    # Par défaut, utilise le nom de l'app en minuscules
    VIDEOS_TABLE_NAME: str = os.getenv(
        "VIDEOS_TABLE_NAME",
        f"videos_{APP_NAME.lower().replace(' ', '_')}"
    )
    
    # Répertoire de données (pour stockage local)
    DATA_DIR: str = os.getenv(
        "DATA_DIR",
        f"data{APP_NAME.replace(' ', '')}"
    )
    
    # ========== MÉTADONNÉES ==========
    # Langue par défaut
    DEFAULT_LANGUAGE: str = os.getenv("BRANDING_DEFAULT_LANGUAGE", "fr")
    
    # Timezone par défaut
    DEFAULT_TIMEZONE: str = os.getenv("BRANDING_DEFAULT_TIMEZONE", "Europe/Paris")
    
    # ========== MÉTHODES UTILITAIRES ==========
    
    @classmethod
    def to_dict(cls) -> Dict[str, any]:
        """Retourne la configuration sous forme de dictionnaire (pour API)"""
        return {
            "app_name": cls.APP_NAME,
            "company_name": cls.COMPANY_NAME,
            "tagline": cls.TAGLINE,
            "description": cls.DESCRIPTION,
            "colors": {
                "primary": cls.PRIMARY_COLOR,
                "primary_dark": cls.PRIMARY_COLOR_DARK,
                "primary_light": cls.PRIMARY_COLOR_LIGHT,
            },
            "logo": {
                "url": cls.LOGO_URL,
                "text": cls.LOGO_TEXT,
            },
            "favicon_url": cls.FAVICON_URL,
            "language": cls.DEFAULT_LANGUAGE,
            "timezone": cls.DEFAULT_TIMEZONE,
        }
    
    @classmethod
    def get_css_variables(cls) -> Dict[str, str]:
        """Retourne les variables CSS pour le branding"""
        return {
            "--primary-color": cls.PRIMARY_COLOR,
            "--primary-color-dark": cls.PRIMARY_COLOR_DARK,
            "--primary-color-light": cls.PRIMARY_COLOR_LIGHT,
        }
    
    @classmethod
    def get_table_name(cls) -> str:
        """Retourne le nom de la table des vidéos"""
        return cls.VIDEOS_TABLE_NAME
    
    @classmethod
    def get_data_dir(cls) -> Path:
        """Retourne le chemin du répertoire de données"""
        return Path(cls.DATA_DIR)


# Instance globale de configuration
branding = BrandingConfig()


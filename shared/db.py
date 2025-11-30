from supabase import create_client
import os

# Load .env file if it exists
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv not installed, assume env vars are set manually

# Load Supabase credentials from environment variables
# ⚠️ SECURITY: Never hardcode secrets! Always use environment variables.
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")

# Import branding configuration
try:
    from config.branding import branding
    VIDEOS_TABLE_NAME = branding.get_table_name()
    DATA_DIR = str(branding.get_data_dir())
except ImportError:
    # Fallback si le module branding n'est pas disponible
    VIDEOS_TABLE_NAME = os.getenv("VIDEOS_TABLE_NAME", "videos_clippo")
    DATA_DIR = os.getenv("DATA_DIR", "data")

# Validate Supabase credentials (tolérant pour tests RAG)
SUPABASE_AVAILABLE = bool(SUPABASE_URL and SUPABASE_KEY)

if not SUPABASE_AVAILABLE:
    import warnings
    warnings.warn(
        "⚠️ Supabase credentials missing. Some features will be unavailable.\n"
        "Set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in .env for full functionality."
    )
    supabase = None
else:
    # Create Supabase client
    supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

# Helper function to get the videos table
def get_videos_table():
    """Returns the videos table reference with the correct table name"""
    return supabase.table(VIDEOS_TABLE_NAME)
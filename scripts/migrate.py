from agentflow.config import Settings
from agentflow.database import Database


if __name__ == "__main__":
    Database(Settings.load().database_url).migrate()
    print("Database migrations are current.")

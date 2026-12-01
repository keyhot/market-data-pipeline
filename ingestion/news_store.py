from abc import ABC, abstractmethod

import pandas as pd

from ingestion.raw_files import raw_news_path, save_csv


class NewsStore(ABC):
    @abstractmethod
    def save(self, ticker_symbol: str, news: pd.DataFrame) -> str:
        pass


class CsvNewsStore(NewsStore):
    def save(self, ticker_symbol: str, news: pd.DataFrame) -> str:
        path = raw_news_path(ticker_symbol)
        save_csv(path, news)
        return str(path)

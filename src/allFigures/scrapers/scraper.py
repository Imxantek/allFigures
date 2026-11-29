import time
from abc import ABC, abstractmethod

import requests
from bs4 import BeautifulSoup

from models.models import StoreEnum, db, Offer, StatusEnum
from schemas.schemas import ScrapedOffer
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
    "Referer": "https://www.google.com/"
}

class Scraper(ABC):
    def __init__(self):
        self.res: ScrapedOffer = ScrapedOffer.empty()
        self.expired_offer:dict[StoreEnum, str] = {
            StoreEnum.YATTA: "Niestety, ten artykuł nie jest już dostępny na naszej stronie.",
            StoreEnum.DYSTRYKTZERO: "Nie byliśmy w stanie odnaleźć tego czego szukasz."
        }
        self.series_set:set[str]=set()
        self.figure_sections:list[str]=[]


    def scrape_all(self):
        for section in self.figure_sections:
            self.scrape(section)

    @abstractmethod
    def scrape(self, url: str | None = None, items_per_page: int = None):
        pass

    @abstractmethod
    def _get_page(self, url: str):
        pass

    @abstractmethod
    def _extract(self, url: str) -> ScrapedOffer | None:
        pass

    def _deactivate(self, store: StoreEnum):
        offers = db.session.query(Offer.link).where(Offer.store == store,
                                                    Offer.status != StatusEnum.ARCHIVAL).all()
        # print(offers)
        count = 0
        print(f"Loaded {len(offers)} offers")
        for offer in offers:
            if self._is_expired(str(offer.link), store):
                print(f"offer {offer.link} is no longer valid - setting expired status")
                record = db.session.query(Offer).filter_by(link=offer.link).first()
                if record:
                    record.status = StatusEnum.ARCHIVAL
                    count += 1
            else:
                print("current offer was not expired")
            time.sleep(0.5)
        db.session.commit()
        print(f"Deactivated {count} offers")

    def _is_expired(self, url: str, store: StoreEnum) -> bool:
        resp = requests.get(url, headers=headers, timeout=30)
        if not resp.ok:
            return True
        soup = BeautifulSoup(resp.content, "html.parser")
        if soup.find(string=self.expired_offer.get(store)):
            return True
        return False

    @abstractmethod
    def scrape_series(self, url: str):
        pass
    @abstractmethod
    def _extract_series(self, url: str):
        pass
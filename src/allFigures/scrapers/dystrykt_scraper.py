import os
import time
from decimal import Decimal

from bs4 import BeautifulSoup
import requests
import re

from pydantic import HttpUrl
from requests import RequestException

from schemas.schemas import ScrapedOffer
from scrapers.scraper import Scraper, headers
from scrapers.scraper_functions import KNOWN_CHARACTERS_CACHE
from models.models import Figure, StatusEnum, StoreEnum, db
from scrapers.scraper_functions import process_scraped_data, get_name_from_cache, init_cache_from_db, get_name_from_mfc, find_with_model
from static.datasets.blacklist import URL_BLACKLIST
from static.datasets.skip_list import SKIPPED_SERIES

class Dystrykt_Scraper(Scraper):
    def __init__(self):
        super().__init__()
        self.figure_sections=[
            # "https://www.dystryktzero.pl/figurki/", "https://www.dystryktzero.pl/statuetki/",
            # "https://www.dystryktzero.pl/figurki-funko-pop-vinyl/",
            "https://www.dystryktzero.pl/mini-figurki-pl/",
            "https://www.dystryktzero.pl/pozostale-figurki-i-popiersia/"
        ]

    def scrape(self, url="https://www.dystryktzero.pl/statuetki/", items_per_page=192):
        init_cache_from_db()
        uri = f"page-1/?items_per_page={items_per_page}"
        full_link = url + uri
        resp = requests.get(full_link, headers=headers, timeout=30)
        page=self._get_page(full_link)
        self._process_page_offers(page)

        soup = BeautifulSoup(resp.content, "html.parser")
        last_page_tag = soup.find("a", {"data-ca-scroll": ".cm-pagination-container",
                                        "class": "cm-history ty-pagination__item hidden-phone ty-pagination__range cm-ajax"})
        if last_page_tag:
            last_page_idx=last_page_tag.get_text().split("-")[1].strip()
        else:
            idxes=soup.find_all("a", {"data-ca-scroll": ".cm-pagination-container", "class": "cm-history ty-pagination__item cm-ajax"})
            last_page_idx=max([idx["data-ca-page"] for idx in idxes])
        for i in range(0, int(last_page_idx) + 1):
            uri = f"page-{i}/?items_per_page={items_per_page}"
            full_link = url + uri
            page=self._get_page(full_link)
            self._process_page_offers(page)

    def _process_page_offers(self, page):
        for product in page:
            time.sleep(1)
            self._extract(product)
            print(self.res)
            process_scraped_data(self.res)


    def _get_page(self, url):
        resp = requests.get(url, headers=headers, timeout=30)
        soup = BeautifulSoup(resp.content, "html.parser")
        products = [product.get("href") for product in soup.find_all("a", class_="product-title")]
        page=[]
        for product in products:
            if product in URL_BLACKLIST:
                print("rejected - url blacklisted!")
                continue
            page.append(product)
        return page

    def extract(self, url):
        self._extract(url)
        return self.res

    def _extract(self, url):
        print(f"Now scraping: {url}")
        self.res = ScrapedOffer.empty()
        try:
            resp = requests.get(url, headers=headers, timeout=30)
            resp.raise_for_status()
        except RequestException as err:
            print(f"Error while connecting to {url}")
            return

        if not resp.ok:
            print("response not ok!")
            return

        soup = BeautifulSoup(resp.content, "html.parser")

        # get fig name
        fig_name_tag = soup.find("h1", class_="ty-product-block-title")
        if fig_name_tag:
            fig_name = fig_name_tag.get_text().strip()
            self.res.fig_name = fig_name
            self.res.offer_title = fig_name

        # get code
        code_tag = soup.find("span", class_="ty-control-group__item")
        if code_tag:
            code = code_tag.get_text().strip()
            self.res.code = code

        # get images
        image_tags = soup.find_all("a", {"class": "cm-image-previewer", "href": True})
        if image_tags:
            image = [img["href"] for img in image_tags]
            self.res.imgs = image

        # get series
        thematics_tag = soup.find(string=re.compile("Tematyka:"))
        if thematics_tag:
            series_value_tags = thematics_tag.find_next("div", class_="ty-product-feature__value")
            if series_value_tags:
                series_tags = series_value_tags.find_all("li", {"class": "ty-product-feature__multiple-item"})
                if series_tags:
                    series_clear = [x for x in series_tags if x.get_text().strip().lower() not in SKIPPED_SERIES]
                    if len(series_clear) > 0:
                        self.res.series_title = series_clear[-1].get_text().strip()

        # get link
        self.res.link=HttpUrl(url)
        self.res.store=StoreEnum.DYSTRYKTZERO

        # get status
        status_tag = soup.find("div", id="ss_product_available")
        if status_tag:
            status_text = status_tag.get_text()
            status = StatusEnum.UNAVAILABLE
            if "Wyprzedany" in status_text:
                status = StatusEnum.ARCHIVAL

            if "Przedsprzedaży" in status_text:
                status = StatusEnum.PREORDER

            if "Dostępny" in status_text or "Pozostała" in status_text:
                status = StatusEnum.AVAILABLE
            self.res.status = status

            if status is not StatusEnum.ARCHIVAL:
                price_tag = soup.find("span", {"class": "ty-price"})
                if price_tag:
                    price = Decimal(price_tag.get_text().split("\xa0")[0].replace(',', '.'))
                    self.res.price = price

        # get manufacturer
        manufacturer_label_tag = soup.find(string=re.compile("Producent:"))
        if manufacturer_label_tag:
            manufacturer_tag = manufacturer_label_tag.find_next("div")
            if manufacturer_tag:
                manufacturer = manufacturer_tag.get_text().strip()
                self.res.manufacturer = manufacturer

        scale_tag = soup.find(string=re.compile("Wysokość:"))
        if scale_tag:
            scale_tag = scale_tag.find_next("div")
            if scale_tag:
                scale = scale_tag.get_text().strip().replace("\n", "")
                self.res.scale = scale

        # get name
        is_fallback = False
        hero_label_tag = soup.find(string=re.compile("Bohater:"))
        if hero_label_tag:
            char_value_tag = hero_label_tag.find_next("div", class_="ty-product-feature__value")
            if char_value_tag:
                char_name_li = char_value_tag.find_all("li", class_="ty-product-feature__multiple-item")
                if len(char_name_li) > 1:
                    return
                else:
                    raw_ch_name = char_name_li[0].get_text().strip()
                    cached_name, _ = get_name_from_cache(raw_ch_name, self.res.series_title)

                    self.res.ch_name = cached_name if cached_name else raw_ch_name

                    if self.res.ch_name not in self.res.fig_name:
                        is_fallback = True


        desc_tag = soup.find("div", id="content_description")
        if desc_tag:
            desc_text = desc_tag.get_text(separator='\n', strip=True).replace('\xa0', ' ').replace('\n', ' ')
            self.res.description = desc_text
            if is_fallback or not self.res.ch_name:
                strongs = desc_tag.find_all("strong")
                if strongs:
                    strong = strongs[0].get_text()
                    self.res.ch_name, is_fallback = get_name_from_cache(strong, self.res.series_title)

        model_char, model_title = find_with_model(self.res.offer_title, self.res.description)
        if not self.res.ch_name or is_fallback:
            self.res.ch_name = model_char
        if not self.res.series_title:
            self.res.series_title = model_title

        if self.res.code and (is_fallback or not self.res.ch_name):
            name, _ = get_name_from_mfc(self.res.code)
            self.res.ch_name = name



    def deactivate_offers(self):
        super()._deactivate(StoreEnum.DYSTRYKTZERO)

    def scrape_series(self, url:str="https://www.dystryktzero.pl/statuetki/"):
        items_per_page = 192
        suffix = f"page-{0}/?items_per_page={items_per_page}"
        first_page = url + suffix
        resp = requests.get(first_page, headers=headers, timeout=60)
        soup = BeautifulSoup(resp.content, "html.parser")
        pagination_tag = soup.find("a", {"data-ca-scroll": ".cm-pagination-container",
                                         "class": "cm-history ty-pagination__item hidden-phone ty-pagination__range cm-ajax"})
        max_page = 0

        if pagination_tag:
            max_page = int(pagination_tag.get_text().split("-")[1].strip())
        print(f"max_page: {max_page}")

        for pg in range(0, max_page):
            print("Extracting page: ", pg)
            suffix = f"page-{pg}/?items_per_page={items_per_page}"
            full_url = url + suffix
            page=self._get_page(full_url)
            for product in page:
                self._extract_series(product)
        return self.series_set

    def _extract_series(self, url:str):
        try:
            resp = requests.get(url, headers=headers, timeout=60)
            resp.raise_for_status()
        except RequestException as e:
            print(f"Error connecting to {url}")
            return
        soup = BeautifulSoup(resp.content, "html.parser")
        thematics_tag = soup.find(string=re.compile("Tematyka:"))
        if thematics_tag:
            series_value_tags = thematics_tag.find_next("div", class_="ty-product-feature__value")
            if series_value_tags:
                series_tags = series_value_tags.find_all("li", {"class": "ty-product-feature__multiple-item"})
                if series_tags:
                    for series_tag in series_tags:
                        series = series_tag.get_text().strip()
                        print(f"series: {series}")
                        self.series_set.add(series)

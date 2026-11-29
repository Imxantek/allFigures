import os
import re
import time
import requests
from pydantic import HttpUrl

from scrapers.scraper_functions import (init_cache_from_db, add_to_cache, get_name_from_mfc,
                                        get_name_from_cache, process_scraped_data, find_with_model)

CURRENT_FILE = os.path.abspath(__file__)
SCRAPERS_DIR = os.path.dirname(CURRENT_FILE)
ALLFIGURES_DIR = os.path.dirname(SCRAPERS_DIR)
SRC_DIR = os.path.dirname(ALLFIGURES_DIR)

from bs4 import BeautifulSoup
from requests import RequestException
from models.models import StatusEnum, StoreEnum
from decimal import Decimal, InvalidOperation
from static.datasets.regex_patterns import patterns
from static.datasets.skip_list import MASTER_SKIP_PATTERN
from static.datasets.blacklist import URL_BLACKLIST, KW_BLACKLIST
from scrapers.scraper import Scraper, headers
from schemas.schemas import ScrapedOffer


class Yatta_Scraper(Scraper):
    def __init__(self):
        super().__init__()
        self.figure_sections=[
            "https://yatta.pl/Figurki,4,s", "https://yatta.pl/Sprowadzane/Figurki,914,s"
        ]




    def scrape(self, url:str="https://yatta.pl/Figurki,4,s", items_per_page=80):
        init_cache_from_db()
        current_page=0
        full_link=f"{url}?A={current_page}&B={items_per_page}"
        resp = requests.get(full_link, headers=headers, timeout=30)

        if not resp.ok:
            print("response not ok!")
            return

        soup = BeautifulSoup(resp.content, "html.parser")
        page=self._get_page(full_link)
        self._process_page_offers(page)
        
        max_a_tag = soup.find("a", string="»")
        match = re.search(r"[?&]A=([^&]+)", max_a_tag.get("href"))

        if match:
            max_a = int(match.group(1))
        else:
            max_a = 0

        for pg in range(1, max_a + 1):
            time.sleep(1)
            full_link = f"{url}?A={pg}&B=80"
            page=self._get_page(full_link)
            self._process_page_offers(page)
    
    def _process_page_offers(self, page:list):
        for product in page:
            time.sleep(1)
            self._extract(product)
            process_scraped_data(self.res)
    
    
    def _get_page(self, link:str):
        resp = requests.get(link, headers=headers, timeout=30)
        soup = BeautifulSoup(resp.content, "html.parser")
        page=[]
        products = soup.find_all("div", {"id": "product_container_large"})
        for product in products:
            current = product.find("a")
            link = "https:" + current.get("href")
            if link in URL_BLACKLIST:
                continue
            page.append(link)
        return page


    def _extract(self, link:str):
        self.res = ScrapedOffer.empty()
        try:
            resp = requests.get(link, headers=headers, timeout=30)
            resp.raise_for_status()
        except RequestException as err:
            print(f"Error while connecting to {link}")
            return

        if not resp.ok:
            print("response not ok!")
            return

        soup = BeautifulSoup(resp.content, "html.parser")

        # name assignment
        raw_title = soup.find("h2", class_="tytul").get_text()
        fig_name = re.sub(r'\s+', ' ', raw_title).strip()

        if fig_name:
            self.res.fig_name = fig_name
            self.res.offer_title = fig_name

        # blacklist check
        if any(word in fig_name.lower() for word in KW_BLACKLIST):
            self.res.fig_name = None
            self.res.link = HttpUrl(link)
            print("blacklisted fig name - returning")
            return

        # price assignment
        price_node = soup.find(string=re.compile("Cena:"))
        if price_node:
            price_tag = price_node.find_next("span")
            if price_tag:
                try:
                    price = Decimal(price_tag.get("content"))
                    self.res.price = price
                except InvalidOperation:
                    pass

        # link assignment
        self.res.link = HttpUrl(link)

        # code assignment
        code_node = soup.find(string=re.compile("ISBN:"))
        if code_node:
            code = code_node.split(':')[1].strip()
            self.res.code = code

        # series assignment
        series_node = soup.find(string=re.compile("Seria:"))
        if series_node:
            series_tag = series_node.find_next_sibling("a")
            if series_tag:
                series_name = series_tag.text.strip()
                self.res.series_title = series_name

        # manufacturer assignment
        manuf_node = soup.find(string=re.compile(r"Producent:|Wydawca:"))
        if manuf_node:
            manuf_tag = manuf_node.find_next_sibling("a")
            if manuf_tag:
                manufacturer = manuf_tag.text.strip()
                self.res.manufacturer = manufacturer

        # status assignment
        status = StatusEnum.AVAILABLE
        if "Preorder:" in fig_name:
            status = StatusEnum.PREORDER
            fig_name = fig_name.replace("Preorder:", "").strip()
            self.res.fig_name = fig_name
        else:
            unav = soup.find(string=re.compile("brak towaru"))
            if unav:
                status = StatusEnum.UNAVAILABLE
        self.res.status = status

        # store assignment
        self.res.store =  StoreEnum.YATTA

        # image assignemnt
        carousel_tag = soup.find("div", class_="image_field")
        if carousel_tag:
            imgs = carousel_tag.find_all("img", {"src": True})
            srces = ["https:" + img['src'] for img in imgs if "size300" in img['src']]
            self.res.imgs = list(dict.fromkeys(srces))

        # description extraction
        desc = soup.find("div", itemprop="description")
        desc_text = desc.get_text(separator='\n', strip=True).replace('\xa0', ' ') if desc else ""
        self.res.description = desc_text.replace('\n', ' ').replace('\r', '').replace('\'', '')


        # search the desc for scale
        match = re.search(r"1/\d+", fig_name + ' ' + desc_text)
        if not match:
            match = re.search(r'\d+\s*cm', fig_name + ' ' + desc_text, re.IGNORECASE)
        scale = match.group(0) if match else ""



        name, is_fallback = get_name_from_cache(fig_name, self.res.series_title)
        if name and not is_fallback:
            self.res.ch_name=name
            print("found name locally")


        if not self.res.ch_name or not self.res.series_title or is_fallback:
            model_name, model_series=find_with_model(self.res.offer_title, self.res.description)
            if not self.res.series_title:
                self.res.series_title = model_series
            if not self.res.ch_name:
                self.res.ch_name = model_name

        if not self.res.ch_name or not self.res.series_title:
            is_fallback=self._init_mfc(is_fallback)

        if not self.res.ch_name or not self.res.series_title or is_fallback:
            self._init_description(is_fallback)

        self.res.scale = scale

    def extract(self, link:str)->ScrapedOffer:
        self._extract(link)
        return self.res

    def deactivate_offers(self):
        super()._deactivate(StoreEnum.YATTA)

    def _init_mfc(self, is_fallback):
        # search MFC for name
        if self.res.code and (not self.res.ch_name or not self.res.scale or is_fallback):
            mfc_char, mfc_scale = get_name_from_mfc(self.res.code)
            if (not self.res.ch_name or is_fallback) and mfc_char:
                self.res.ch_name = mfc_char
                is_fallback = False
            if not self.res.scale and mfc_scale:
                self.res.scale = mfc_scale
        return is_fallback


    def _init_description(self, is_fallback):
        fig_strp = self.res.fig_name
        if self.res.series_title:
            fig_strp = fig_strp.replace(self.res.series_title, "").strip()
        if self.res.manufacturer:
            fig_strp = fig_strp.replace(self.res.manufacturer, "").strip()
        fig_strp = re.sub(r'[^a-zA-Z0-9/\-() ]', "", fig_strp).strip()

        # search the description for character name
        # clear the fig name, removing the title and manufacturer
        if (not self.res.ch_name or is_fallback) and fig_strp and self.res.description:
            desc_name, desc_is_fallback = self._get_name_from_desc(fig_strp, self.res.description, self.res.series_title)
            if desc_name:
                cached_desc_name, cached_fallback = get_name_from_cache(desc_name, self.res.series_title)
                if cached_desc_name and not cached_fallback:
                    self.res.ch_name = cached_desc_name
                elif not desc_is_fallback:
                    self.res.ch_name = desc_name
                elif not self.res.ch_name:
                    self.res.ch_name = desc_name

    def _get_name_from_desc(self, fig_strp, desc, series_title=""):
        fallback_name = None
        series_lower = series_title.lower() if series_title else ""

        # first method of extracting figure names - regex based search with fallback

        combined_text = f"{fig_strp}. {desc}"
        for pattern in patterns:
            match = re.search(pattern, combined_text)  # checking for matching patterns
            if match:
                extracted_name = match.group(1).strip()
                contains_skip = False

                # checking if any of the extracted words are in the skip pattern
                contains_skip = bool(MASTER_SKIP_PATTERN.search(extracted_name))

                if contains_skip:
                    continue

                # this part of the code is responsible for handling cases in where the
                # character name is also the name of the series
                # fe naruto, harry potter, godzilla
                # if the regex finds such name, it saves it for later
                # when other methods of extracting names fail, the fallback is assigned
                # Example of such figure:
                # Naruto Shippuden Grandista PVC Prize Figure - Uchiha Sasuke

                # split the regex and check the original fig_name
                if any(part in fig_strp for part in extracted_name.split()):
                    # if the regex finding is in the series name or vice versa
                    if series_lower and (
                            extracted_name.lower() in series_lower or series_lower in extracted_name.lower()):
                        if not fallback_name:
                            # located a fallback
                            fallback_name = extracted_name
                        continue
                    # else the name is matches the regex and isnt a fallback
                    return extracted_name, False

        # another way of matching names - uppercase words matching between the fig_name and description

        # clearing using the master regex pattern
        clean_fig_strip = MASTER_SKIP_PATTERN.sub("", fig_strp)
        # removing the double spaces
        clean_fig_strip = " ".join(clean_fig_strip.split())

        fig_split = clean_fig_strip.split(" ")
        name = []

        for word in fig_split:
            # checking if the word is uppercase
            if not word or not word[0].isupper():
                continue
            # checking if the uppercase word in the fig_name also appears in the desc
            if re.search(rf'\b{re.escape(word)}\b', desc, re.IGNORECASE):
                name.append(word)
        # merge the name
        carved_name = " ".join(name)
        if carved_name:
            # the same check as above, fallback logic.
            if series_lower and (carved_name.lower() in series_lower or series_lower in carved_name.lower()):
                if not fallback_name:
                    fallback_name = carved_name
            else:
                return carved_name, False
        return fallback_name, True

    def scrape_series(self, url: str):
        for i in range(0, 23):
            suffix = f"?A={i}&B=80"
            url = f"{url}{suffix}"
            page=self._get_page(url)
            for product in page:
                self._extract_series(product)
        return self.series_set


    def _extract_series(self, url: str):
        try:
            resp = requests.get(url, headers=headers, timeout=60)
            resp.raise_for_status()
        except RequestException as e:
            print(f"Error connecting to {url}")
            return
        soup = BeautifulSoup(resp.content, "html.parser")
        series_node = soup.find(string=re.compile("Seria:"))
        if series_node:
            series_tag = series_node.find_next_sibling("a")
            if series_tag:
                series_name = series_tag.text.strip()
                self.series_set.add(series_name)



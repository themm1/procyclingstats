import inspect
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, Type

import requests
from selectolax.lexbor import LexborHTMLParser

# Use cloudscraper when the optional dependency is installed.
try:
    import cloudscraper
    HAS_CLOUDSCRAPER = True
except ImportError:
    HAS_CLOUDSCRAPER = False

from .errors import ExpectedParsingError

class Scraper:
    """Base class for all scraping classes."""
    BASE_URL: str = "https://www.procyclingstats.com/"
    
    # Headers to mimic a real browser and avoid being blocked by anti-scraping measures
    DEFAULT_HEADERS = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        'Accept-Language': 'en-US,en;q=0.5',
        'Accept-Encoding': 'gzip, deflate, br',
        'Connection': 'keep-alive',
        'Upgrade-Insecure-Requests': '1',
    }

    # Shared session to maintain cookies
    _session = None
    _scraper = None  # cloudscraper instance

    _public_nonparsing_methods = (
        "update_html",
        "parse",
        "relative_url",
        "fetch_html",  
    )
    """Public methods that aren't called by `parse` method."""

    def __init__(self, url: str, html: Optional[str] = None,
                 update_html: bool = True) -> None:
        """
        Creates scraper object that is by default ready for HTML parsing. Call
        parsing methods to parse data from HTML.

        :param url: URL of procyclingstats page to parse. Either absolute or
            relative.
        :param html: HTML to be parsed from, defaults to None. When passing the
            parameter, set `update_html` to False to prevent overriding or
            making useless request.
        :param update_html: Whether to make request to given URL and update
            `self.html`. When False `self.update_html` method has to be called
            manually to make object ready for parsing. Defaults to True.

        :raises ValueError: When given HTML or HTML from given URL is invalid,
            e.g. 'Page not found' is contained in the HTML.
        """
        # validate given URL
        self._url = self._make_url_absolute(url)
        self._html = None
        if html:
            self._html = LexborHTMLParser(html)
            if not self._html_valid():
                raise ValueError("Given HTML is invalid.")
            self._set_up_html()
        if update_html:
            self.update_html()
            if not self._html_valid():
                raise ValueError(
                    f"HTML from given URL is invalid: '{self.url}'")
            self._set_up_html()

    def __repr__(self) -> str:
        return f"{type(self).__name__}(url='{self.url}')"

    @property
    def url(self) -> str:
        """Absolute URL from URL that was passed when constructing."""
        return self._url

    @property
    def html(self) -> LexborHTMLParser:
        """
        HTML that is used for parsing.

        :raises AttributeError: when HTML is None
        """
        if self._html is None:
            raise AttributeError(
                "In order to access HTML, update it using " +
                "`self.update_html` method.")
        return self._html

    def relative_url(self) -> str:
        """
        Makes relative URL from absolute url (cuts `self.BASE_URL` from URL).

        :return: Relative URL.
        """
        return "/".join(self._url.split("/")[3:])

    @classmethod
    def _get_session(cls):
        """
        Obtain or create a session to make requests.
        Use cloudscraper if available for the HTTP session.
        """
        if HAS_CLOUDSCRAPER:
            if cls._scraper is None:
                cls._scraper = cloudscraper.create_scraper(
                    browser={
                        'browser': 'chrome',
                        'platform': 'windows',
                        'desktop': True
                    }
                )
            return cls._scraper
        else:
            if cls._session is None:
                cls._session = requests.Session()
                cls._session.headers.update(cls.DEFAULT_HEADERS)
            return cls._session

    def _make_request(self, url: str) -> str:
        """
        Make a request with error handling and retry.

        :param url: URL to make the request to.
        :return: HTML as string.
        """
        session = self._get_session()
        max_retries = 3
        
        for attempt in range(max_retries):
            try:
                response = session.get(url, timeout=30)

                # Check if it's a Cloudflare challenge page
                if 'Just a moment' in response.text or response.status_code == 403:
                    if attempt < max_retries - 1:
                        time.sleep(2 ** attempt)  # Exponential backoff
                        continue
                    else:
                        if HAS_CLOUDSCRAPER:
                            details = (
                                "cloudscraper is installed but the request is "
                                "still blocked. Use an authorized access "
                                "method or contact the site owner."
                            )
                        else:
                            details = (
                                "Install the optional 'cloudscraper' "
                                "dependency to try its session; access is "
                                "not guaranteed."
                            )
                        raise ConnectionError(
                            f"Request blocked (HTTP 403 or Cloudflare "
                            f"challenge) for {url}. {details}"
                        )
                
                return response.text
                
            except requests.RequestException as e:
                if attempt < max_retries - 1:
                    time.sleep(2 ** attempt)
                    continue
                raise ConnectionError(f"Failed to fetch {url}: {e}")
        
        return ""

    def update_html(self) -> None:
        """
        Calls request to `self.url` and updates `self.html` to LexborHTMLParser
        object created from returned HTML.
        """
        html_str = self._make_request(self._url)
        self._html = LexborHTMLParser(html_str)

    def fetch_html(self, url: str) -> LexborHTMLParser:
        """
        Fetches HTML from given URL and returns it as LexborHTMLParser object.

        :param url: URL to fetch HTML from.
        :return: LexborHTMLParser object created from fetched HTML.
        """
        html_str = self._make_request(url)
        return LexborHTMLParser(html_str)
    
    def parse(self,
            exceptions_to_ignore: Tuple[
            Type[Exception], ...] = (ExpectedParsingError,),
            none_when_unavailable: bool = True) -> Dict[str, Any]:
        """
        Creates JSON like dict with parsed data by calling all parsing methods.
        Keys in dict are methods names and values parsed data

        :param exceptions_to_ignore: Tuple of exceptions that should be
            ignored when raised by parsing methods. Defaults to
            ``(ExpectedParsingError,)``
        :param none_when_unavailable: Whether to set dict value to None when
            method raises ignored exception. When False the key value pair is
            skipped. Defaults to True.
        :return: Dict with parsing methods mapping to parsed data.
        """
        parsing_methods = self._parsing_methods()
        parsed_data = {}
        for method_name, method in parsing_methods:
            try:
                parsed_data[method_name] = method()
            except exceptions_to_ignore:
                if none_when_unavailable:
                    parsed_data[method_name] = None
        return parsed_data

    def _decompose_url(self) -> List[str]:
        """
        Splits relative URL to list of strings.

        :return: Splitted relative URL without empty strings.
        """
        splitted_url = self.relative_url().split("/")
        return [part for part in splitted_url if part]

    def _parsing_methods(self) -> List[Tuple[str, Callable]]:
        """
        Gets all parsing methods from a class. That are all public methods
        except of methods listed in `_public_nonparsing_methods`.

        :return: List of tuples parsing methods names and parsing methods.
        """
        methods = inspect.getmembers(self, predicate=inspect.ismethod)
        parsing_methods = []
        for method_name, method in methods:
            if (method_name[0] != "_"
                and method_name not in self._public_nonparsing_methods):
                parsing_methods.append((method_name, method))
        return parsing_methods

    def _make_url_absolute(self, url: str) -> str:
        """
        Makes absolute URL from given url (adds `self.base_url` to URL if
        needed).

        :param url: URL to format.
        :return: Absolute URL.
        """
        if "https" not in url:
            if url[0] == "/":
                url = self.BASE_URL + url[1:]
            else:
                url = self.BASE_URL + url
        return url

    def _set_up_html(self):
        """
        Empty method that should be overridden by subclasses if it's needed to
        modify HTML before parsing.
        """

    def _html_valid(self) -> bool:
        """
        Checks whether given HTML is valid based on some known invalid formats
        of invalid HTMLs.

        :return: True if given HTML is valid, otherwise False.
        """
        try:
            # Try multiple selectors for page title
            page_title_element = (
                self.html.css_first(".page-title > .main > h1") or
                self.html.css_first(".page-title > .title > h1") or
                self.html.css_first(".page-title h1")
            )

            if page_title_element:
                page_title = page_title_element.text(strip=True)
                assert page_title != "Page not found"
            
            # Check for technical difficulties message
            page_content_div = self.html.css_first("div.page-content > div")
            if page_content_div:
                page_title2 = page_content_div.text(strip=True)
                assert page_title2 != (
                    "Due to technical difficulties this page is temporarily unavailable."
                )

            return True
        except (AssertionError, AttributeError):
            return False
        
    def _find_header_table(self, header_text: str) -> Optional[LexborHTMLParser]:
        """
        Manually locate the stages table using selectolax tree traversal.
        """
        for h4 in self.html.css("h4" or "h2"):
            if h4.text(strip=True).lower() == header_text.lower():
                # Traverse siblings to find the next <table class="basic">
                sibling = h4.next
                while sibling:
                    if sibling.tag == "table" and "basic" in sibling.attributes.get("class", ""):
                        return sibling
                    sibling = sibling.next
        return None
    
    def _find_header_list(self, header_text: str, list_classes: Optional[List[str]] = None) -> Optional[LexborHTMLParser]:
        """
        Manually locate a list element following a header using selectolax tree traversal.
        Can handle both ul and ol elements.
            
        :param header_text: The text content of the header to search for
        :param list_classes: Optional list of CSS classes that the list element must contain.
            If None, will match any ul/ol element with "list" class.
         """
        if list_classes is None:
            list_classes = ["list"]
            
        for h4 in self.html.css("h4"):
            if h4.text(strip=True).lower() == header_text.lower():
                # Traverse siblings to find the next <ul> or <ol> with specified classes
                sibling = h4.next
                while sibling:
                    if sibling.tag in ("ul", "ol"):
                        element_classes = sibling.attributes.get("class", "").split()
                        if all(cls in element_classes for cls in list_classes):
                            return sibling
                    sibling = sibling.next
        return None

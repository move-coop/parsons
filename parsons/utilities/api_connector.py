from __future__ import annotations

import logging
import urllib.parse
from collections.abc import Mapping
from http import HTTPStatus
from typing import TYPE_CHECKING, overload

import requests
import requests_ratelimiter
from pyrate_limiter import Duration, Limiter, Rate
from requests.exceptions import HTTPError
from simplejson.errors import JSONDecodeError
from typing_extensions import (
    deprecated,  # TODO(bmos): import from warnings when Python >= 3.13
)

from parsons import Table

from ._api_connector_types import (
    _AuthType,
    _DataType,
    _HeadersType,
    _JsonType,
    _ParamsType,
)

# There are here for backwards compatibility, but deprecating
# them with a warning would required overriding __getattr__
_Auth = _AuthType
_Headers = _HeadersType
_Data = _DataType
_Params = _ParamsType


if TYPE_CHECKING:
    from collections.abc import Container
    from typing import Literal

logger = logging.getLogger(__name__)


class APIConnector:
    """
    Low level class for API requests that other connectors can utilize.

    It is understood that there are many standards for REST APIs and
    it will be difficult to create a universal connector.
    The goal of this class is create series of utilities that can be
    mixed and matched to, hopefully, meet the needs of the specific API.

    """

    def __init__(
        self,
        uri: str,
        headers: _HeadersType | None = None,
        auth: _AuthType | None = None,
        pagination_key: str | None = None,
        data_key: str | None = None,
        *,
        ratelimit: Limiter | Rate | int | None = None,
        session: requests.Session | None = None,
    ) -> None:
        """
        Initialize the APIConnector.

        Args:
            uri:
                The base uri for the api.
                Must include a trailing ``/``.
                E.g. ``http://myapi.com/v1/``.
            headers: The request headers
            auth: The request authorization parameters
            pagination_key:
                The name of the key in the response json
                where the pagination url is located.
                Required for pagination.
            data_key:
                The name of the key in the response json
                where the data is contained.
                Required if the data is nested in the response json.
            ratelimit:
                The rate limit to use in the connectors.
                Can be a :class:`~pyrate_limiter.limiter.Limiter` instance,
                a :class:`~pyrate_limiter.limiter.Rate` instance, or
                an integer representing the number of requests per second,
                or None to disable rate limiting.
            session:
                A preconfigured :class`~requests.Session` for advanced users.
                If using `session`, `ratelimit` must be None.

        Raises:
            ValueError:
                If both `session` and `ratelimit` are provided.

        """
        # Add a trailing slash if it's missing
        if not uri.endswith("/"):
            uri = uri + "/"

        self.uri = uri
        self.pagination_key = pagination_key
        self.data_key = data_key

        if session and ratelimit:
            err_msg = "session and ratelimit cannot both be provided"
            raise ValueError(err_msg)

        if session:
            self.session = session
        elif ratelimit:
            if isinstance(ratelimit, Rate):
                ratelimit = Limiter(ratelimit)
            elif isinstance(ratelimit, int):
                ratelimit = Limiter(requests_ratelimiter.Rate(ratelimit, Duration.SECOND))
            self.session = requests_ratelimiter.LimiterSession(limiter=ratelimit)
        else:
            self.session = requests.Session()

        if auth:
            self.session.auth = auth

        if headers:
            # requests expects this to be a CaseInsensitiveDict, but we allow any Mapping
            self.session.headers = headers  # type: ignore [ty:invalid-assignment]

    @property
    @deprecated("Use '.session.auth' instead. Removal expected on or after 2028-07-01.")
    def auth(self):
        """
        Access the authentication handler from the :class:`~requests.Session`.

        .. version-deprecated:: v6.2.0

            Removal expected on or after 2028-07-01.

        """

    @auth.getter
    @deprecated("Use '.session.auth' instead. Removal expected on or after 2028-07-01.")
    def auth(self) -> _AuthType:
        return self.session.auth

    @auth.setter
    @deprecated("Use '.session.auth' instead. Removal expected on or after 2028-07-01.")
    def auth(self, value: _AuthType | None) -> None:
        self.session.auth = value

    @auth.deleter
    @deprecated("Use '.session.auth' instead. Removal expected on or after 2028-07-01.")
    def auth(self) -> None:
        del self.session.auth

    @property
    @deprecated("Use '.session.headers' instead. Removal expected on or after 2028-07-01.")
    def headers(self):
        """
        Access the headers from the :class:`~requests.Session`.

        .. version-deprecated:: v6.2.0

            Removal expected on or after 2028-07-01.

        """

    @headers.getter
    @deprecated("Use '.session.headers' instead. Removal expected on or after 2028-07-01.")
    def headers(self) -> _HeadersType:
        return self.session.headers

    @headers.setter
    @deprecated("Use '.session.headers' instead. Removal expected on or after 2028-07-01.")
    def headers(self, value: _HeadersType | None) -> None:
        self.session.headers = value  # type: ignore [ty:invalid-assignment]

    @headers.deleter
    @deprecated("Use '.session.headers' instead. Removal expected on or after 2028-07-01.")
    def headers(self) -> None:
        del self.session.headers

    def request(
        self,
        url: str,
        req_type: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        *,
        json: _JsonType | None = None,
        data: _DataType | None = None,
        params: _ParamsType | None = None,
        raise_on_error: bool = True,
        additional_headers: _HeadersType | None = None,
        **kwargs,
    ) -> requests.Response:
        """
        Make a request using requests libary.

        Args:
            url:
                The url request string.
                If ``url`` is a relative URL,
                it will be joined with the ``uri`` of the ``APIConnector`.
                If ``url`` is an absolute URL, it will be used as is.
            req_type: The request type.
            json:
                The payload of the request object.
                By using json, it will automatically serialize the dictionary.
            data:
                The payload of the request object.
                Use instead of json in some instances.
            params:
                The parameters to append to the url.
                E.g. ``http://myapi.com/things?id=1``
            raise_on_error:
                If the request yields an error status code (anything above 400),
                raise an :class:`HTTPError`. In most cases, this should be ``True``,
                however in some cases, if you are looping through data,
                you might want to ignore individual failures.
            additional_headers:
                Additional headers to include in this specific request.
                If a header key exists in both ``self.headers`` and
                ``additional_headers``, the value from ``additional_headers``
                takes precedence. This does not mutate ``self.headers``.
            `**kwargs`:
                Additional keyword arguments to add to the :class:`~requests.Request`.

        """
        full_url = urllib.parse.urljoin(self.uri, url)
        complete_headers: _Headers = {}
        if self.session.headers:
            complete_headers.update(self.session.headers)
        if additional_headers:
            complete_headers.update(additional_headers)

        req = requests.Request(
            req_type,
            full_url,
            headers=complete_headers,
            auth=self.session.auth,
            json=json,
            data=data,
            **kwargs,
        )
        if params:
            req.params = params

        resp = self.session.send(req.prepare())

        if raise_on_error:
            self.validate_response(resp)

        return resp

    @overload
    def get_request(
        self,
        url: str,
        *,
        params: _ParamsType | None = None,
        return_format: Literal["json"] = "json",
        raise_on_error: bool = True,
        **kwargs,
    ) -> _JsonType: ...

    @overload
    def get_request(
        self,
        url: str,
        *,
        params: _ParamsType | None = None,
        return_format: Literal["content"],
        raise_on_error: bool = True,
        **kwargs,
    ) -> bytes: ...

    def get_request(
        self,
        url: str,
        *,
        params: _ParamsType | None = None,
        return_format: Literal["json", "content"] = "json",
        raise_on_error: bool = True,
        **kwargs,
    ) -> _JsonType | bytes:
        """
        Make a GET request.

        Args:
            url: A complete and valid url for the api request.
            params: The request parameters.
            raise_on_error:
                If the request yields an error status code (anything above 400),
                raise an error. In most cases, this should be ``True``,
                however in some cases, if you are looping through data,
                you might want to ignore individual failures.
            `**kwargs`:
                Additional keyword arguments to pass to the :class:`~requests.Request`.

        Returns:
            The :meth:`requests.Response.json` from the response if `return_format` is ``json``,
            or :attr:`requests.Response.content` from the response if `return_format` is ``content``.

        Raises:
            RuntimeError: If return_format is not ``json`` or ``content``.

        """
        if return_format not in ["json", "content"]:
            err_msg = f"{return_format} is not a valid format, change to json or content"
            raise RuntimeError(err_msg)

        r = self.request(url, "GET", params=params, raise_on_error=raise_on_error, **kwargs)

        try:
            self.validate_response(r)

        except HTTPError:
            if raise_on_error:
                raise

            err_msg = f"HTTPError: {r.status_code} {r.reason}"
            logger.warning(err_msg)
            return None

        if return_format == "json":
            return r.json()

        if return_format == "content":
            return r.content

        return None

    def post_request(
        self,
        url: str,
        *,
        params: _ParamsType | None = None,
        data: _DataType | None = None,
        json: _JsonType | None = None,
        success_codes: Container[HTTPStatus | int] | None = None,
        raise_on_error: bool = True,
        **kwargs,
    ) -> _JsonType | int | None:
        """
        Make a POST request.

        Args:
            url: A complete and valid url for the api request
            params: The request parameters
            data: A data object to post
            json: A JSON object to post
            success_codes:
                The expected success code to be returned.
                If not provided, accepts 200, 201, 202, and 204.
            raise_on_error:
                If the request yields an error status code (anything above 400),
                raise an error. In most cases, this should be ``True``,
                however in some cases, if you are looping through data,
                you might want to ignore individual failures.
            `**kwargs`:
                Additional keyword arguments to pass to :class:`~requests.Request`.

        Returns:
            If successful, json data from :meth:`requests.Response.json`
            or :attr:`requests.Response.status_code`, as available.
            ``None`` if the request fails and `raise_on_error` is ``False``.

        """
        r = self.request(
            url,
            "POST",
            params=params,
            data=data,
            json=json,
            raise_on_error=raise_on_error,
            **kwargs,
        )

        # Check for a valid success code for the POST.
        # Some APIs return messages with the success code and some do not.
        # Be able to account for both of these types.
        if success_codes is None:
            success_codes = [
                HTTPStatus.OK,
                HTTPStatus.CREATED,
                HTTPStatus.ACCEPTED,
                HTTPStatus.NO_CONTENT,
            ]

        if r.status_code in success_codes:
            if self.json_check(r):
                return r.json()

            return r.status_code

        return None

    def delete_request(
        self,
        url: str,
        *,
        params: _ParamsType | None = None,
        success_codes: list[int] | None = None,
        raise_on_error: bool = True,
        **kwargs,
    ) -> _JsonType | int | None:
        """
        Make a DELETE request.

        Args:
            url: A complete and valid url for the api request
            params: The request parameters
            success_codes:
                The expected success codes to be returned.
                If not provided, accepts 200, 201, and 204.
            raise_on_error:
                If the request yields an error status code (anything above 400),
                raise an error. In most cases, this should be ``True``,
                however in some cases, if you are looping through data,
                you might want to ignore individual failures.
            `**kwargs`:
                Additional keyword arguments to pass to :class:`~requests.Request`.

        Returns:
            If successful, json data from :meth:`requests.Response.json`
            or :attr:`requests.Response.status_code`, as available.
            ``None`` if the request fails and `raise_on_error` is ``False``.

        """
        r = self.request(url, "DELETE", params=params, raise_on_error=raise_on_error, **kwargs)

        # Check for a valid success code for the POST.
        # Some APIs return messages with the success code and some do not.
        # Be able to account for both of these types.
        if success_codes is None:
            success_codes = [
                HTTPStatus.OK,
                HTTPStatus.CREATED,
                HTTPStatus.NO_CONTENT,
            ]

        if r.status_code in success_codes:
            if self.json_check(r):
                return r.json()

            return r.status_code

        return None

    def put_request(
        self,
        url: str,
        *,
        data: _DataType | None = None,
        json: _JsonType | None = None,
        params: _ParamsType | None = None,
        success_codes: list[int] | None = None,
        raise_on_error: bool = True,
        **kwargs,
    ) -> _JsonType | int | None:
        """
        Make a PUT request.

        Args:
            url: A complete and valid url for the api request
            data: A data object to post
            json: A JSON object to post
            params: The request parameters
            success_codes:
                The expected success codes to be returned.
                If not provided, accepts 200, 201, and 204.
            raise_on_error:
                If the request yields an error status code (anything above 400),
                raise an error. In most cases, this should be ``True``,
                however in some cases, if you are looping through data,
                you might want to ignore individual failures.
            `**kwargs`:
                Additional keyword arguments to pass to :class:`~requests.Request`.

        Returns:
            If successful, json data from :meth:`requests.Response.json`
            or :attr:`requests.Response.status_code`, as available.
            ``None`` if the request fails and `raise_on_error` is ``False``.

        """
        r = self.request(
            url, "PUT", params=params, data=data, json=json, raise_on_error=raise_on_error, **kwargs
        )

        # Check for a valid success code for the POST.
        # Some APIs return messages with the success code and some do not.
        # Be able to account for both of these types.
        if success_codes is None:
            success_codes = [
                HTTPStatus.OK,
                HTTPStatus.CREATED,
                HTTPStatus.NO_CONTENT,
            ]

        if r.status_code in success_codes:
            if self.json_check(r):
                return r.json()

            return r.status_code

        return None

    def patch_request(
        self,
        url: str,
        *,
        params: _ParamsType | None = None,
        data: _DataType | None = None,
        json: _JsonType | None = None,
        success_codes: list[int] | None = None,
        raise_on_error: bool = True,
        **kwargs,
    ) -> _JsonType | int | None:
        """
        Make a PATCH request.

        Args:
            url: A complete and valid url for the api request
            params: The request parameters
            data: A data object to post
            json: A JSON object to post
            success_codes:
                The expected success codes to be returned.
                If not provided, accepts 200, 201, and 204.
            raise_on_error:
                If the request yields an error status code (anything above 400),
                raise an error. In most cases, this should be ``True``,
                however in some cases, if you are looping through data,
                you might want to ignore individual failures.
            `**kwargs`:
                Additional keyword arguments to pass to :class:`~requests.Request`.

        Returns:
            If successful, json data from :meth:`requests.Response.json`
            or :attr:`requests.Response.status_code`, as available.
            ``None`` if the request fails and `raise_on_error` is ``False``.

        """
        r = self.request(
            url,
            "PATCH",
            params=params,
            data=data,
            json=json,
            raise_on_error=raise_on_error,
            **kwargs,
        )

        # Check for a valid success code for the POST.
        # Some APIs return messages with the success code and some do not.
        # Be able to account for both of these types.
        if success_codes is None:
            success_codes = [
                HTTPStatus.OK,
                HTTPStatus.CREATED,
                HTTPStatus.NO_CONTENT,
            ]

        if r.status_code in success_codes:
            if self.json_check(r):
                return r.json()

            return r.status_code

        return None

    def validate_response(self, resp: requests.Response) -> None:
        """
        Validate that the response is not an error code.

        If it is, then raise an error and display the error message.

        """
        try:
            resp.raise_for_status()

        except HTTPError as e:
            message = f"Code: {resp.status_code}; URL: {resp.url}"

            if resp.reason:
                message += f"; Reason: {resp.reason}"

            elif resp.text:
                message += f"; Text: {resp.text}"

            # Some errors return JSONs with useful info about the error.
            if self.json_check(resp):
                message += f"; JSON: {resp.json()}"

            raise HTTPError(message) from e

    @overload
    def data_parse(self, resp: _JsonType) -> _JsonType: ...

    @overload
    def data_parse(self, resp: list) -> list: ...

    def data_parse(self, resp: _JsonType | list) -> _JsonType | list:
        """
        Determine if the response json has nested data.

        If it is nested, it just returns the data.
        This is useful in dealing with requests that might return multiple records,
        while others might return only a single record.

        """
        # TODO(jburchard): Some response jsons are enclosed in a list.
        # Need to deal with unpacking and/or not assuming that it is going to be a dict.

        # In some instances responses are just lists.
        if isinstance(resp, list):
            return resp

        if self.data_key and isinstance(resp, Mapping) and self.data_key in resp:
            return resp[self.data_key]

        return resp

    # There are many different ways in which APIs indicate whether there is a next page
    # of data following the initial request. The goal is build out a series of utilities
    # that mean most of the most common use cases.

    def next_page_check_url(self, resp: dict[str, _JsonType]) -> bool:
        """
        Determine if there is a next page.

        This requires that the response json contains a pagination key
        that is empty if there is not a next page.

        """
        if self.pagination_key and self.pagination_key in resp:
            return bool(resp[self.pagination_key])

        return False

    def json_check(self, resp: requests.Response) -> bool:
        """Check if a response has a json included in it."""
        try:
            resp.json()
            return True

        except JSONDecodeError:
            return False

    def convert_to_table(self, data: list | _JsonType) -> Table:
        """Create a Parsons table from a data element."""
        return Table(data) if isinstance(data, list) else Table([data])

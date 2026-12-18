from pydantic import BaseModel


class Track(BaseModel):
    id: str
    name: str
    artist_name: str
    duration: int
    shareurl: str
    license_ccurl: str = ""
    audiodownload_allowed: bool
    audiodownload: str = ""

    @property
    def downloadable(self) -> bool:
        return self.audiodownload_allowed and bool(self.audiodownload)

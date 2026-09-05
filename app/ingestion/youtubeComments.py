from app.clients.youtube import list_comment_threads
from app.config.constants import YOUTUBE_COMMENTS_AMOUNT


def getYoutubeComments(id, order, title=None):
    rows = list_comment_threads(id, order, YOUTUBE_COMMENTS_AMOUNT)
    return [{"Id": id, "Title": title, **row} for row in rows]

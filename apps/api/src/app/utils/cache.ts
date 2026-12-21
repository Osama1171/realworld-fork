import { NextFunction, Request, Response } from 'express';
import * as apiCache from 'apicache';

export const CACHE_GROUP_ARTICLES = 'articles';
export const CACHE_GROUP_PROFILES = 'profiles';

/**
 * Response cache that is safe for authenticated routes.
 *
 * apicache keys on the URL only by default, so a response computed for one user
 * (current user, feed, favorited/following flags) was served to every caller,
 * including callers with no token. The Authorization header is now part of the key,
 * and each response is put in a group so writes can invalidate it.
 */
export const cacheFor = (duration: string, group: string) => {
  const middleware = apiCache.middleware(duration, undefined, {
    appendKey: (req: Request) => req.headers.authorization ?? '',
  });

  return (req: Request, res: Response, next: NextFunction) => {
    (req as Request & { apicacheGroup?: string }).apicacheGroup = group;
    middleware(req, res, next);
  };
};

/**
 * Invalidates cache groups for a write route: once before the handler runs and
 * again when a successful response has been sent, so a read that races the write
 * cannot leave a stale entry behind.
 */
export const invalidate =
  (...groups: string[]) =>
  (req: Request, res: Response, next: NextFunction) => {
    groups.forEach(group => apiCache.clear(group));
    res.on('finish', () => {
      if (res.statusCode < 400) {
        groups.forEach(group => apiCache.clear(group));
      }
    });
    next();
  };

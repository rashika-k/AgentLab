# AL-9 review sheet

Gold answers were drafted by an agent and are **not verified**. For each task: read the SQL, check it answers the question, check the answer. `verified` stays false until you have done this.

Things worth checking on every row: ties behind a `LIMIT 1` (two items sharing the top spot), rounding, and whether the docs numbers (59 customers, maxsize 128) are the ones in `data/docs`.

## t01 (dev)

**Question:** Find the country with the most customers. What is the average invoice total among invoices billed to that country? Round to 2 decimals.

**Gold answer:** `5.75`

**Why this SQL:** Inner query picks the country with most customers; outer averages invoice totals billed to it.

```sql
SELECT ROUND(AVG(Total),2)
  FROM Invoice
  WHERE BillingCountry=(SELECT Country
  FROM Customer
  GROUP BY Country
  ORDER BY COUNT(*) DESC
  LIMIT 1)
```

- [ ] I checked this one

## t02 (dev)

**Question:** Find the customer with the highest total invoice spend and look up their support rep. What percent of all customers does that rep support? Use the total customer count stated in the docs. Round to 1 decimal.

**Gold answer:** `30.5`

**Why this SQL:** Finds top spender, their support rep, counts that rep's customers, divides by the docs count 59.

```sql
SELECT ROUND(100.0*(SELECT COUNT(*)
  FROM Customer
  WHERE SupportRepId=(SELECT SupportRepId
  FROM Customer
  WHERE CustomerId=(SELECT CustomerId
  FROM Invoice
  GROUP BY CustomerId
  ORDER BY SUM(Total) DESC
  LIMIT 1)))/59,1)
```

- [ ] I checked this one

## t03 (dev)

**Question:** The docs state how many customers Chinook has. Divide total invoice revenue by that count without rounding, then subtract the result from the highest single-customer total spend. Round only the final difference to 2 decimals.

**Gold answer:** `10.15`

**Why this SQL:** Max customer spend minus (total revenue / docs count 59), rounded only at the end.

```sql
SELECT ROUND((SELECT MAX(s)
  FROM (SELECT SUM(Total) s
  FROM Invoice
  GROUP BY CustomerId))-(SELECT SUM(Total)
  FROM Invoice)/59.0,2)
```

- [ ] I checked this one

## t04 (dev)

**Question:** Take the two artists with the most albums. By how many hours does the combined track length of the first exceed that of the second? Round to 2 decimals.

**Gold answer:** `8.81`

**Why this SQL:** Sums track milliseconds for the artist with most albums and the runner-up, converts the gap to hours.

```sql
SELECT ROUND(((SELECT SUM(t.Milliseconds)
  FROM Track t
  JOIN Album al USING(AlbumId)
  WHERE al.ArtistId=(SELECT ArtistId
  FROM Album
  GROUP BY ArtistId
  ORDER BY COUNT(*) DESC
  LIMIT 1 OFFSET 0))-(SELECT SUM(t.Milliseconds)
  FROM Track t
  JOIN Album al USING(AlbumId)
  WHERE al.ArtistId=(SELECT ArtistId
  FROM Album
  GROUP BY ArtistId
  ORDER BY COUNT(*) DESC
  LIMIT 1 OFFSET 1)))/3600000.0,2)
```

- [ ] I checked this one

## t05 (dev)

**Question:** Of the tracks in the genre with the most tracks, how many appear on at least one invoice line, and what percent of that genre's tracks is that? Answer as 'count, percent' with the percent rounded to 1 decimal.

**Gold answer:** `745, 57.4`

**Why this SQL:** Takes the biggest genre, counts its tracks that appear on any invoice line, divides by its track count.

```sql
SELECT n||', '||ROUND(100.0*n/total,1)
  FROM (SELECT (SELECT COUNT(DISTINCT il.TrackId)
  FROM InvoiceLine il
  JOIN Track t USING(TrackId)
  WHERE t.GenreId=g) n,(SELECT COUNT(*)
  FROM Track
  WHERE GenreId=g) total
  FROM (SELECT GenreId g
  FROM Track
  GROUP BY GenreId
  ORDER BY COUNT(*) DESC
  LIMIT 1))
```

- [ ] I checked this one

## t06 (dev)

**Question:** How many minutes longer is the single longest track than the average track length in the library? Round to 2 decimals.

**Gold answer:** `81.56`

**Why this SQL:** Longest track minus average track length, converted from milliseconds to minutes.

```sql
SELECT ROUND((MAX(Milliseconds)-AVG(Milliseconds))/60000.0,2)
  FROM Track
```

- [ ] I checked this one

## t07 (dev)

**Question:** The cache notes in the docs give a default maxsize. How many invoices have an InvoiceId greater than that number, and what is their combined total? Answer as 'count, total' with the total rounded to 2 decimals.

**Gold answer:** `284, 1614.5`

**Why this SQL:** Counts invoices with id above the docs maxsize 128 and sums their totals.

```sql
SELECT COUNT(*)||', '||ROUND(SUM(Total),2)
  FROM Invoice
  WHERE InvoiceId>128
```

- [ ] I checked this one

## t08 (dev)

**Question:** Which employee supports the most customers, and what is the total invoice revenue from that employee's customers? Answer as 'Full Name, total' with the total rounded to 2 decimals.

**Gold answer:** `Jane Peacock, 833.04`

**Why this SQL:** Support rep with most customers, then the sum of those customers' invoices.

```sql
SELECT e.FirstName||' '||e.LastName||', '||ROUND(SUM(i.Total),2)
  FROM Employee e
  JOIN Customer c ON c.SupportRepId=e.EmployeeId
  JOIN Invoice i USING(CustomerId)
  WHERE e.EmployeeId=(SELECT SupportRepId
  FROM Customer
  GROUP BY SupportRepId
  ORDER BY COUNT(*) DESC
  LIMIT 1)
```

- [ ] I checked this one

## t09 (dev)

**Question:** Which calendar year (by InvoiceDate) has the highest total invoice revenue, and by how much does it exceed the year with the lowest total? Answer as 'year, difference' with the difference rounded to 2 decimals.

**Gold answer:** `2022, 31.99`

**Why this SQL:** Yearly invoice sums: best year and the max-minus-min gap.

```sql
SELECT (SELECT y
  FROM (SELECT strftime('%Y',InvoiceDate) y,SUM(Total) s
  FROM Invoice
  GROUP BY y
  ORDER BY s DESC
  LIMIT 1))||', '||ROUND((SELECT MAX(s)-MIN(s)
  FROM (SELECT SUM(Total) s
  FROM Invoice
  GROUP BY strftime('%Y',InvoiceDate))),2)
```

- [ ] I checked this one

## t10 (dev)

**Question:** Which artist earned the most revenue (sum of UnitPrice times Quantity on invoice lines)? How many distinct tracks by that artist were sold at least once?

**Gold answer:** `123`

**Why this SQL:** Top artist by line revenue, then distinct tracks of theirs that were ever sold.

```sql
SELECT COUNT(DISTINCT il.TrackId)
  FROM InvoiceLine il
  JOIN Track t USING(TrackId)
  JOIN Album al USING(AlbumId)
  WHERE al.ArtistId=(SELECT al2.ArtistId
  FROM InvoiceLine il2
  JOIN Track t2 USING(TrackId)
  JOIN Album al2 USING(AlbumId)
  GROUP BY al2.ArtistId
  ORDER BY SUM(il2.UnitPrice*il2.Quantity) DESC
  LIMIT 1)
```

- [ ] I checked this one

## t11 (dev)

**Question:** Which media type has the fewest tracks, and how many megabytes (Bytes divided by 1,000,000) do all its tracks total? Round to 2 decimals.

**Gold answer:** `61.32`

**Why this SQL:** Media type with fewest tracks, then sum of its bytes in megabytes.

```sql
SELECT ROUND(SUM(Bytes)/1000000.0,2)
  FROM Track
  WHERE MediaTypeId=(SELECT MediaTypeId
  FROM Track
  GROUP BY MediaTypeId
  ORDER BY COUNT(*) ASC
  LIMIT 1)
```

- [ ] I checked this one

## t12 (dev)

**Question:** Find the album with the most tracks. Who is its artist, and how many distinct customers bought at least one track from it? Answer as 'Artist, count'.

**Gold answer:** `Lenny Kravitz, 15`

**Why this SQL:** Album with most tracks, its artist, and distinct customers who bought from it.

```sql
SELECT a.Name||', '||(SELECT COUNT(DISTINCT i.CustomerId)
  FROM InvoiceLine il
  JOIN Invoice i USING(InvoiceId)
  JOIN Track t USING(TrackId)
  WHERE t.AlbumId=al.AlbumId)
  FROM Album al
  JOIN Artist a USING(ArtistId)
  WHERE al.AlbumId=(SELECT AlbumId
  FROM Track
  GROUP BY AlbumId
  ORDER BY COUNT(*) DESC
  LIMIT 1)
```

- [ ] I checked this one

## t13 (dev)

**Question:** What is the average invoice total for BillingCountry USA minus the average invoice total for all other billing countries combined? Round to 2 decimals.

**Gold answer:** `0.12`

**Why this SQL:** Average invoice total for USA minus the average for all other countries.

```sql
SELECT ROUND((SELECT AVG(Total)
  FROM Invoice
  WHERE BillingCountry='USA')-(SELECT AVG(Total)
  FROM Invoice
  WHERE BillingCountry<>'USA'),2)
```

- [ ] I checked this one

## t14 (dev)

**Question:** Which composer has the most tracks (ignore tracks with no composer), and what is the total revenue from invoice lines for that composer's tracks? Round to 2 decimals.

**Gold answer:** `57.42`

**Why this SQL:** Composer with most tracks (non-null), then revenue from invoice lines of their tracks.

```sql
SELECT ROUND(SUM(il.UnitPrice*il.Quantity),2)
  FROM InvoiceLine il
  JOIN Track t USING(TrackId)
  WHERE t.Composer=(SELECT Composer
  FROM Track
  WHERE Composer IS NOT NULL
  GROUP BY Composer
  ORDER BY COUNT(*) DESC
  LIMIT 1)
```

- [ ] I checked this one

## t15 (dev)

**Question:** The cache notes in the docs give a default maxsize. Among playlists with more tracks than that number, how many are there, and what is the difference between the largest and smallest of their track counts? Answer as 'count, difference'.

**Gold answer:** `5, 3077`

**Why this SQL:** Playlists with more than 128 tracks: how many, and the spread between largest and smallest.

```sql
SELECT COUNT(*)||', '||(MAX(n)-MIN(n))
  FROM (SELECT COUNT(*) n
  FROM PlaylistTrack
  GROUP BY PlaylistId
  HAVING COUNT(*)>128)
```

- [ ] I checked this one

## t16 (dev)

**Question:** Which genre has the highest revenue (sum of UnitPrice times Quantity on invoice lines), and what percent of total revenue from all invoice lines is that? Answer as 'Genre, percent' with the percent rounded to 1 decimal.

**Gold answer:** `Rock, 35.5`

**Why this SQL:** Top genre by line revenue and its share of all line revenue.

```sql
SELECT g.Name||', '||ROUND(100.0*SUM(il.UnitPrice*il.Quantity)/(SELECT SUM(UnitPrice*Quantity)
  FROM InvoiceLine),1)
  FROM InvoiceLine il
  JOIN Track t USING(TrackId)
  JOIN Genre g USING(GenreId)
  GROUP BY g.GenreId
  ORDER BY SUM(il.UnitPrice*il.Quantity) DESC
  LIMIT 1
```

- [ ] I checked this one

## t17 (dev)

**Question:** Jane Peacock is a support rep. What is the total invoice revenue in calendar year 2023 (by InvoiceDate) from her customers? Round to 2 decimals.

**Gold answer:** `184.34`

**Why this SQL:** Invoices from Jane Peacock's customers in 2023, summed.

```sql
SELECT ROUND(SUM(i.Total),2)
  FROM Invoice i
  JOIN Customer c USING(CustomerId)
  JOIN Employee e ON e.EmployeeId=c.SupportRepId
  WHERE e.FirstName='Jane' AND e.LastName='Peacock' AND strftime('%Y',i.InvoiceDate)='2023'
```

- [ ] I checked this one

## t18 (dev)

**Question:** Find the billing country with the highest total invoice revenue. How many customers live in that country (Customer.Country), and what is the revenue per customer? Answer as 'count, revenue per customer' with the second value rounded to 2 decimals.

**Gold answer:** `13, 40.24`

**Why this SQL:** Top billing country by revenue, its customer count, and revenue divided by that count.

```sql
SELECT (SELECT COUNT(*)
  FROM Customer
  WHERE Country=bc)||', '||ROUND(rev/(SELECT COUNT(*)
  FROM Customer
  WHERE Country=bc),2)
  FROM (SELECT BillingCountry bc,SUM(Total) rev
  FROM Invoice
  GROUP BY 1
  ORDER BY 2 DESC
  LIMIT 1)
```

- [ ] I checked this one

## t19 (dev)

**Question:** Among tracks priced 1.99, which genre has the most, what is the combined price of that genre's 1.99 tracks, and what percent of all 1.99 tracks is it? Answer as 'Genre, total price, percent' with the percent rounded to 1 decimal.

**Gold answer:** `TV Shows, 185.07, 43.7`

**Why this SQL:** Among 1.99 tracks, the genre with most, its price sum, and its share of all 1.99 tracks.

```sql
SELECT g.Name||', '||ROUND(SUM(t.UnitPrice),2)||', '||ROUND(100.0*COUNT(*)/(SELECT COUNT(*)
  FROM Track
  WHERE UnitPrice=1.99),1)
  FROM Track t
  JOIN Genre g USING(GenreId)
  WHERE t.UnitPrice=1.99
  GROUP BY g.GenreId
  ORDER BY COUNT(*) DESC
  LIMIT 1
```

- [ ] I checked this one

## t20 (dev)

**Question:** Find the customer with the highest total invoice spend. How many invoices do they have, and what is their average invoice total? Answer as 'Full Name, invoices, average' with the average rounded to 2 decimals.

**Gold answer:** `Helena Holý, 7, 7.09`

**Why this SQL:** Top-spending customer with their invoice count and average invoice total.

```sql
SELECT c.FirstName||' '||c.LastName||', '||COUNT(*)||', '||ROUND(AVG(i.Total),2)
  FROM Customer c
  JOIN Invoice i USING(CustomerId)
  WHERE c.CustomerId=(SELECT CustomerId
  FROM Invoice
  GROUP BY CustomerId
  ORDER BY SUM(Total) DESC
  LIMIT 1)
```

- [ ] I checked this one

## t21 (heldout)

**Question:** Among billing countries with at least 5 invoices, which has the highest average invoice total, and how much higher is that average than the overall average invoice total across all invoices? Answer as 'Country, difference' with the difference rounded to 2 decimals.

**Gold answer:** `Chile, 1.01`

**Why this SQL:** Among countries with 5+ invoices, highest average minus the overall average.

```sql
SELECT BillingCountry||', '||ROUND(AVG(Total)-(SELECT AVG(Total)
  FROM Invoice),2)
  FROM Invoice
  GROUP BY BillingCountry
  HAVING COUNT(*)>=5
  ORDER BY AVG(Total) DESC
  LIMIT 1
```

- [ ] I checked this one

## t22 (heldout)

**Question:** The docs state how many customers Chinook has. What percent of those customers have no Company on record, and how many percentage points is that above the percent with no Fax on record? Use the docs count as the denominator. Round only the final difference to 1 decimal.

**Gold answer:** `3.4`

**Why this SQL:** Share of customers with no Company minus share with no Fax, both over the docs count 59.

```sql
SELECT ROUND(100.0*(SELECT COUNT(*)
  FROM Customer
  WHERE Company IS NULL)/59-100.0*(SELECT COUNT(*)
  FROM Customer
  WHERE Fax IS NULL)/59,1)
```

- [ ] I checked this one

## t23 (heldout)

**Question:** Which artist has the most distinct tracks, how many albums do they have, and what is the average number of tracks per album for that artist? Answer as 'Artist, albums, average' with the average rounded to 2 decimals.

**Gold answer:** `Iron Maiden, 21, 10.14`

**Why this SQL:** Artist with most tracks, their album count, and tracks per album.

```sql
SELECT ar.Name||', '||COUNT(DISTINCT al.AlbumId)||', '||ROUND(1.0*COUNT(t.TrackId)/COUNT(DISTINCT al.AlbumId),2)
  FROM Artist ar
  JOIN Album al USING(ArtistId)
  JOIN Track t USING(AlbumId)
  GROUP BY ar.ArtistId
  ORDER BY COUNT(t.TrackId) DESC
  LIMIT 1
```

- [ ] I checked this one

## t24 (heldout)

**Question:** Find the genre with the second-most tracks. How many hours long are all of its tracks combined? Round to 2 decimals.

**Gold answer:** `37.45`

**Why this SQL:** Second-largest genre by track count, total length in hours.

```sql
SELECT ROUND(SUM(Milliseconds)/3600000.0,2)
  FROM Track
  WHERE GenreId=(SELECT GenreId
  FROM Track
  GROUP BY GenreId
  ORDER BY COUNT(*) DESC
  LIMIT 1 OFFSET 1)
```

- [ ] I checked this one

## t25 (heldout)

**Question:** Which employee supports the fewest customers? What is the total invoice revenue from that employee's customers, and what is the average revenue per customer? Answer as 'Full Name, total, average' with both numbers rounded to 2 decimals.

**Gold answer:** `Steve Johnson, 720.16, 40.01`

**Why this SQL:** Rep with fewest customers, their customers' revenue, and revenue per customer.

```sql
SELECT e.FirstName||' '||e.LastName||', '||ROUND(SUM(i.Total),2)||', '||ROUND(SUM(i.Total)/COUNT(DISTINCT c.CustomerId),2)
  FROM Employee e
  JOIN Customer c ON c.SupportRepId=e.EmployeeId
  JOIN Invoice i USING(CustomerId)
  WHERE e.EmployeeId=(SELECT SupportRepId
  FROM Customer
  GROUP BY SupportRepId
  ORDER BY COUNT(*) ASC
  LIMIT 1)
  GROUP BY e.EmployeeId
```

- [ ] I checked this one

## t26 (heldout)

**Question:** Which calendar year (by InvoiceDate) has the fewest invoices, and what percent of all invoices were issued in that year? Answer as 'year, percent' with the percent rounded to 1 decimal.

**Gold answer:** `2025, 19.4`

**Why this SQL:** Year with fewest invoices and that year's share of all invoices.

```sql
SELECT strftime('%Y',InvoiceDate)||', '||ROUND(100.0*COUNT(*)/(SELECT COUNT(*)
  FROM Invoice),1)
  FROM Invoice
  GROUP BY strftime('%Y',InvoiceDate)
  ORDER BY COUNT(*) ASC
  LIMIT 1
```

- [ ] I checked this one

## t27 (heldout)

**Question:** Rank artists by revenue (sum of UnitPrice times Quantity on invoice lines). What percent of the top artist's revenue does the second-ranked artist's revenue equal? Round to 1 decimal.

**Gold answer:** `76.4`

**Why this SQL:** Second-ranked artist's revenue as a percent of the top artist's.

```sql
SELECT ROUND(100.0*(SELECT SUM(il.UnitPrice*il.Quantity)
  FROM InvoiceLine il
  JOIN Track t USING(TrackId)
  JOIN Album al USING(AlbumId)
  GROUP BY al.ArtistId
  ORDER BY 1 DESC
  LIMIT 1 OFFSET 1)/(SELECT SUM(il.UnitPrice*il.Quantity)
  FROM InvoiceLine il
  JOIN Track t USING(TrackId)
  JOIN Album al USING(AlbumId)
  GROUP BY al.ArtistId
  ORDER BY 1 DESC
  LIMIT 1 OFFSET 0),1)
```

- [ ] I checked this one

## t28 (heldout)

**Question:** Which composer has the second-most tracks (ignore tracks with no composer), and on how many distinct albums do that composer's tracks appear?

**Gold answer:** `4`

**Why this SQL:** Second-most-prolific composer and how many distinct albums they appear on.

```sql
SELECT COUNT(DISTINCT AlbumId)
  FROM Track
  WHERE Composer=(SELECT Composer
  FROM Track
  WHERE Composer IS NOT NULL
  GROUP BY Composer
  ORDER BY COUNT(*) DESC
  LIMIT 1 OFFSET 1)
```

- [ ] I checked this one

## t29 (heldout)

**Question:** Add the customer count stated in the docs to the default lru_cache maxsize stated in the docs. How many tracks have a TrackId at or below that sum, and what is their combined UnitPrice? Answer as 'count, total' with the total rounded to 2 decimals.

**Gold answer:** `187, 185.13`

**Why this SQL:** Docs customers 59 plus maxsize 128 gives 187; counts and sums tracks with TrackId up to 187.

```sql
SELECT COUNT(*)||', '||ROUND(SUM(UnitPrice),2)
  FROM Track
  WHERE TrackId<=187
```

- [ ] I checked this one

## t30 (heldout)

**Question:** Who does the Sales Manager report to, and how many customers do the Sales Manager's direct reports support in total? Answer as 'Full Name, count'.

**Gold answer:** `Andrew Adams, 59`

**Why this SQL:** Sales Manager's boss, then customers supported by the manager's direct reports.

```sql
SELECT b.FirstName||' '||b.LastName||', '||(SELECT COUNT(*)
  FROM Customer
  WHERE SupportRepId IN (SELECT EmployeeId
  FROM Employee
  WHERE ReportsTo=m.EmployeeId))
  FROM Employee m
  JOIN Employee b ON b.EmployeeId=m.ReportsTo
  WHERE m.Title='Sales Manager'
```

- [ ] I checked this one

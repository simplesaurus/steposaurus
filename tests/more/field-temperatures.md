# Field station temperatures

Cleans a season of temperature logs from several field stations and works
out each station's monthly average and highest temperature.

## You'll need

```inputs
logs:
  label: the loggers' export, a row per reading
  type: File
  format: csv
  columns: [station, date, temp_f, status]
```

## Clean the readings

Leaves out faulty and blank readings, and converts to °C.

```step
skip: status == "error" or temp_f == ""
reason: the logger reported a fault
```

```step
calculate:
  - temp_c = (temp_f - 32) * 5 / 9
  - month = month(date)
```

## Monthly summary

Averages each station's readings for each month.

```step
summarise:
  - mean_temp = mean(temp_c)
  - highest = max(temp_c)
  - readings = count(temp_c)
for-each: [station, month]
```

## Results

```results
save:
  mean_temp: monthly.xlsx
chart:
  data: mean_temp
  mark: line
  x: month
  y: mean_temp
  colour: station
```

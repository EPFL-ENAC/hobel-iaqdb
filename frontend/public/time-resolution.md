## How readings are combined

The studies in the database measure at different time steps, from one minute to several days. To compare these readings, Explore calculates means over common time intervals.

#### Hourly, daily and space means

For each dataset, space, instrument and pollutant, Explore calculates:

- Hourly mean: the mean of the readings in each clock hour, in the local time that the study recorded. For example, up to 60 readings for an instrument that reads every minute, or 6 for an instrument that reads every 10 minutes.
- Daily mean: the mean of the readings on each day. Readings that cover only part of a day still give a daily mean.
- Space mean: the mean of all the readings in a space in the selected period.

An hour or a day without readings has no mean.

#### Which mean a chart uses

Most charts use the averaging time of the reference. A one-hour reference compares with hourly means, and a daily reference with daily means. A yearly reference compares with space means. Readings that cover less than one year still give a space mean.

Charts without a reference use daily means. The monthly pattern always shows daily means, but its share above the reference uses the averaging time of the reference.

The relationship charts pair the hourly means of two pollutants from the same dataset, space and hour. They put the pairs of all the selected datasets together.

The reading note under the title of each chart says which mean it uses.

#### How much each record counts

The medians, the percentiles and the shares above a reference count each hourly or daily mean once. A long record thus counts more than a short one. Datasets and spaces do not have equal weight.

The record counts, for example in "Records by pollutant", count each reading before Explore calculates the means.

#### What is left out, and what is not

Explore leaves out summary statistics that a study reports, for example a monthly mean or a 95th percentile. The database keeps them, but the charts do not show them yet.

#### Samples taken over a period

Some instruments give one value for a whole period, for example a passive sampler left in a room for 7 days, or a filter weighed after 24 hours. Explore gives each sample an averaging time from the length of its period:

| Length of the sample | Averaging time | Charts that show it |
| --- | --- | --- |
| 1 hour or less | 1 hour | every chart, as a reading |
| more than 1 hour, up to 25 hours | 1 day | the charts of daily means and of the mean of each space |
| more than 25 hours | long term | the charts of the mean of each space |

A daily sample counts as one daily mean on the day it starts. The limit is 25 hours and not 24, because a 24-hour sampler often stops some minutes late. A sample of several days or weeks does not show in the charts of hourly or daily means, because its mean is not an hourly or a daily mean. With a long-term reference, the chart compares the mean of each space with the reference, and the samples of the space count in that mean. A sample counts as one reading.

The relationship charts leave out every sample longer than one hour. The record counts include every sample, on the day it starts.

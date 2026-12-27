---
title: "Data Wrangling and Predictive Analytics for ICC Cricket World Cup 2019 using Pyspark & Python (Part 1 of 2)"
date: 2019-05-29
description: "Scraping ESPNcricinfo for every ICC Cricket World Cup 2019 player's ODI record, cleaning it with PySpark and charting it in an interactive notebook."
menu:
  sidebar:
    name: Data Wrangling for ICC Cricket World Cup 2019 (Part 1 of 2)
    identifier: cricket2019-part1
    parent: cricket2019
    weight: 10
tags: ["Cricket", "PySpark", "Python", "Web Scraping", "Time Series", "Qubole"]
categories: ["Data Analytics"]
images: ["hero.png"]
---

*Originally published on [LinkedIn](https://www.linkedin.com/pulse/data-wrangling-predictive-analytics-icc-cricket-world-pradeep-reddy/) on May 29, 2019.*

Cricket is a game I always loved, growing up as a kid in India. Cricket World Cup is an ODI tournament organized by International Cricket Council(ICC) once every four years and the current edition which will start on May 30th 2019 will be held in England and Wales, UK. In this blog series, Using the cricket data available in the data rich http://www.stats.espncricinfo.com portal, I will focus first on data wrangling to analyze the historical ODI player performances before diving into forecasting the performance of one of the top 10 Cricketers for ICC Cricket World Cup 2019 in the 2nd part of the series.

The end goal in this part of the series is to build an interactive web form leveraging Qubole Notebook's [dynamic input forms](https://docs.qubole.com/en/latest/user-guide/notebooks-and-dashboards/notebooks/dynamic-form.html) capability with drop downs that respond to change of selection by collecting/filtering the data associated with the selected player and refresh the respective charts as demonstrated in the below animated gif. if you are interested in learning about the recipe for this in python & pyspark, please read on.

![Animated Qubole notebook: choosing a player in the drop-downs refreshes the charts, here Virat Kohli's runs against balls faced and minutes, and his strike rate by run range](p1-01.gif)

***Note:*** *When using or referencing the content here, Please be mindful of ESPNCricinfo terms of use at* [http://www.espncricinfo.com/ci/content/site/company/terms_use.html](http://www.espncricinfo.com/ci/content/site/company/terms_use.html)

In ESPNCricinfo website, Every player that ever played international cricket is chronicled with a unique profile (player id). for example: if you search for Virat Kohli in espncricinfo website, you will be linked to his profile page [http://www.espncricinfo.com/india/content/player/253802.html](http://www.espncricinfo.com/india/content/player/253802.html) . Hence the profile (player id) of Virat Kohli can be inferred from the url as 253802. The idea here is to start from the tournament [squads page](http://www.espncricinfo.com/ci/content/squad/index.html?object=1144415) and acquire player meta data as well as historical batting/bowler data. For this purpose, We will use a simple and elegant python package [BeautifulSoup](https://pypi.org/project/beautifulsoup4/) to parse and crawl the website pages.

After acquiring the cricket world cup 2019 squad list, The utility function getTeamData in the code block below crawls through the squads page of each participating team (Eg: England Squad Page: [http://www.espncricinfo.com/ci/content/squad/1181195.html](http://www.espncricinfo.com/ci/content/squad/1181195.html)) to acquire the player profiles.
```
%pyspark
def getTeamData(team_squad_name, team_squad_url):
    team_squad_df=pd.DataFrame({})
    s=requests.get(team_squad_url)
    s_soup = BeautifulSoup(s.content, "html.parser")
    for div in s_soup.findAll("div", {"role":"main"}):
        for li in div.findAll("li"):
            player_details = {}
            player_img_src = li.find('img')['src']
            for h3 in li.findAll('h3'):
                a = h3.find('a', href=True)
                player_name=a.text.strip();
                player_profile=re.search(r'player\/(.*?).html', a['href']).group(1)
                h3_span=h3.find('span')
                if h3_span:
                    main_role = h3_span.text
                else:
                    main_role = 'player'
                player_details['PlayerID']=player_profile
                player_details['PlayerName']=player_name
                player_details['PlayerImg']="http://www.espncricinfo.com%s" % player_img_src
                player_details['PlayerMainRole']=main_role
                for span in h3.parent.findAll('span'):
                    if(span.parent.name!='h3'):
                      keyValues=span.text.split(':')
                      player_details[keyValues[0].strip()]=keyValues[1].strip()
            team_squad_df=team_squad_df.append(player_details, ignore_index=True)
            team_squad_df['Country']=team_squad_name.replace(" Squad", "")
    return(team_squad_df)
```

Following the acquisition of all the player profiles, Another utility function getPlayerData can be used to retrieve all the historical batting/bowling records from stats.espncricinfo.com
```
def getPlayerData(player_data, _type="batting", _class=2, _view="innings"):
    try:
       
        player_url="http://stats.espncricinfo.com/ci/engine/player/%s.html?class=%s;template=results;type=%s;view=%s\n" \
                % (player_data['PlayerID'],_class,_type,_view)
        df=pd.read_html(player_url)
        if _type=="batting":
            cols = list(range(0,9))
            cols.extend([10,11,12])
        else:
            cols = list(range(0,7))
            cols.extend([8,9,10])
        df=df[3].iloc[:, cols]
        df['Country']=player_data['Country']
        df['PlayerID']=player_data['PlayerID']
        df['PlayerName']=player_data['PlayerName']
        df['RecordType']=_type
        df['PlayerImg']=player_data['PlayerImg']
        df['PlayerMainRole']=player_data['PlayerMainRole']
        df['Age']=player_data['Age']
        df['Batting']=player_data['Batting']
        df['Bowling']=player_data['Bowling']
        df['PlayerRole']=player_data['Playing role']
    except Exception as ex:
      print("Exception:{}; No Innings Data for:{}"\
                            .format(str(ex),player_url))
      df=pd.DataFrame({})
      pass
    return(df)
```

The below code block demonstrates the use of Python's multiprocessing capabilities to independently and asynchronously acquire all the player historical batting/bowling records. This fast-tracks the data acquisition and all the historical data associated with every participating player in ICC Cricket World Cup. on my Spark cluster master with 4 vCPU’s and 30 gigs of Memory average processing time was observed to be a little over 2 minutes on average which is quite impressive.
```
import requests
import sys
import re
from lxml import html
from bs4 import BeautifulSoup
import pandas as pd
from multiprocessing import Pool
from pyspark.sql.types import *
from multiprocessing.pool import ThreadPool

batting_dfs=list()
bowling_dfs=list()

if __name__ == '__main__':
    pool=ThreadPool()
    #fetch worldcup squad list
    r = requests.get("http://www.espncricinfo.com/ci/content/squad/index.html?object=1144415")
    soup = BeautifulSoup(r.content, "html.parser")
    for ul in soup.findAll("ul", class_="squads_list"):
     for a_team in ul.findAll("a", href=True):
      team_squad_df = getTeamData(a_team.text,\
                  "http://www.espncricinfo.com"+a_team['href'])
  
      for index, row in team_squad_df.iterrows():
        try:
            def getBatsmanCallback(resultDF):
                if not resultDF.empty:
                    batting_dfs.append(resultDF)
            pool.apply_async(getPlayerData, args = (row,"batting", ),\
                                callback = getBatsmanCallback)
          
            def getBowlerCallback(resultDF):
                if not resultDF.empty:
                    bowling_dfs.append(resultDF)
            pool.apply_async(getPlayerData, args = (row, "bowling", ),\
                                callback = getBowlerCallback)
            #resultDF=getPlayerData(row,"bowling")
            #getBowlerCallback(resultDF)
        except Exception as ex:
          print("Exception in Main:"+str(ex))
          pass
    pool.close()
    pool.join()
```

All the independently collected data associated with each Player is not clean, so lets use the distributed data processing power of Apache Spark by combining all the data and projecting it to apache spark distributed memory for doing data cleansing in a distributed manner.
```
from pyspark.sql.types import *
from pyspark.sql.functions import *

batting_df = pd.DataFrame({})
bowling_df = pd.DataFrame({})

for df in batting_dfs:
    batting_df=batting_df.append(df)
    
for df in bowling_dfs:
    bowling_df=bowling_df.append(df)

batting_schema = StructType([StructField("Runs", StringType(), True),StructField("Mins", StringType(), True),StructField("BF", StringType(), True),StructField("4s", StringType(), True),StructField("6s", StringType(), True),StructField("SR", StringType(), True),StructField("Pos", StringType(), True),StructField("Dismissal", StringType(), True),StructField("Inns", StringType(), True),StructField("Opposition", StringType(), True),StructField("Ground", StringType(), True),StructField("Start Date", StringType(), True),StructField("Country", StringType(), True),StructField("PlayerID", StringType(), True),StructField("PlayerName", StringType(), True),StructField("RecordType", StringType(), True),StructField("PlayerImg", StringType(), True),StructField("PlayerMainRole", StringType(), True),StructField("Age", StringType(), True),StructField("Batting", StringType(), True),StructField("Bowling", StringType(), True),StructField("PlayerRole", StringType(), True)])

batting_spark_df=sqlContext.createDataFrame(batting_df,schema=batting_schema)

bowling_schema = StructType([ StructField("Overs", StringType(), True),StructField("Mdns", StringType(), True),StructField("Runs", StringType(), True),StructField("Wkts", StringType(), True),StructField("Econ", StringType(), True),StructField("Pos", StringType(), True),StructField("Inns", StringType(), True),StructField("Opposition", StringType(), True),StructField("Ground", StringType(), True),StructField("Start Date", StringType(), True),StructField("Country", StringType(), True),StructField("PlayerID", StringType(), True),StructField("PlayerName", StringType(), True),StructField("RecordType", StringType(), True),StructField("PlayerImg", StringType(), True),StructField("PlayerMainRole", StringType(), True),StructField("Age", StringType(), True),StructField("Batting", StringType(), True),StructField("Bowling", StringType(), True),StructField("PlayerRole", StringType(), True)])

bowling_spark_df=sqlContext.createDataFrame(bowling_df,schema=bowling_schema)

#distributed data cleansing operations to prepare data for analysis using matplotlib
clean_batting_spark_df = batting_spark_df\
     .filter("Runs!= 'DNB' AND Runs!='sub' AND Runs!='absent' AND Runs!='TDNB'")\
     .withColumn('Runs', regexp_replace('Runs', '[*]', ''))\
     .withColumn('Mins', regexp_replace('Mins', '[-]', '0'))

clean_bowling_spark_df = bowling_spark_df.filter(\
                          "Overs!= 'DNB' AND Overs!='TDNB'")
```

Now that we have a clean dataset, any given batsman and bowler data can be filtered and collected back to the Cluster Master's Python process for analyzing and plotting visualizations for better insights on player traits and trends. The below code block filters on Virat Kohli and plots a pie chart of his dismissals.
```
matplotlib.pyplot as plt
import seaborn as sns
from pylab import rcParams
from skimage import io

selectedPlayerProfile=253802

# Set figure size
rcParams['figure.figsize'] = 8,4

if selectedCountry==selectedPlayerCountry:
    batsman = clean_batting_spark_df\
             .filter(batting_spark_df.PlayerID == selectedPlayerProfile)\
             .toPandas()

    d = batsman['Dismissal']   
    # Convert to data frame
    df = pd.DataFrame(d)
    df1=df['Dismissal'].groupby(df['Dismissal']).count()
    df2 = pd.DataFrame(df1)
    df2.columns=['Count']
    df3=df2.reset_index(inplace=False)

    image = io.imread(selectedPlayerImg)
    fig, ax = plt.subplots()
    explode = [0] * len(df3['Dismissal'])
    explode[1] = 0.1
    ax.pie(df3['Count'], explode= explode, labels=df3['Dismissal'],autopct='%1.1f%%',shadow=True, startangle=90)
     
    atitle = selectedPlayerName +  "-Pie chart of dismissals"
    plt.suptitle(atitle, fontsize=24)
    newax = fig.add_axes([0.8, 0.8, 0.2, 0.2], anchor='NE', zorder=-1)
    newax.imshow(image)
    newax.axis('off')
    z.showplot(plt)
    plt.gcf().clear()
```

![Pie chart of Virat Kohli's ODI dismissals: caught 59.4%, not out 16.9%, bowled 10.0%, lbw 5.9%, run out 5.5%](p1-02.png)

The below code block filters on Trent Boult from New Zealand to provide insights on his historic bowling performances to analyze Runs conceded & Wickets taken.
```
import seaborn as sns
from pylab import rcParams
from skimage import io

selectedPlayerProfile=277912

bowler = clean_bowling_spark_df\
         .filter(clean_bowling_spark_df.PlayerID == selectedBowlerProfile)\
         .toPandas()
    
if not bowler.empty:
   bowler['Runs']=pd.to_numeric(bowler['Runs'])
   bowler['Wkts']=pd.to_numeric(bowler['Wkts'])
   # Set figure size
   rcParams['figure.figsize'] = 8,4
   image = io.imread(selectedBowlerImg)
   fig, ax  = plt.subplots()
   atitle = selectedBowlerName + "- Wickets vs Runs conceded"
   ax = sns.boxplot(x='Wkts', y='Runs', data=bowler)
   plt.title(atitle,fontsize=18)
   plt.xlabel('Wickets')
   newax = fig.add_axes([0.8, 0.8, 0.2, 0.2], anchor='NE', zorder=-1)
   newax.imshow(image)
   newax.axis('off')
   //Qubole's matplotlib show, replace with plt.plot for other platforms
   z.showplot(plt)
   plt.gcf().clear()
```

![Box plots of the runs Trent Boult conceded in ODI innings, for each number of wickets he took](p1-03.png)

There are several other charts that can be built using the curated data as demonstrated in the animated gif annotated at the beginning of this article. The interactiveness of selecting a player to see the respective charts and analysis was possible through Qubole Notebook's dynamic forms capability inherited from Zeppelin. Complete Qubole notebook(zeppelin export) for this post can be found at my github repo ( https://raw.githubusercontent.com/Pradeep39/QuboleNotebooks/master/Cricket_World_Cup_2019_Data_Wrangling ).

#### Conclusion:

In [part2 of this series]({{< relref "posts/Predictive Analytics for ICC Cricket World Cup 2019/Part 2 - Predictive Analytics for ICC Cricket World Cup 2019/index.md" >}}), based on the data curated here for ICC Cricket world cup 2019, I intend to focus on one of the players to forecast their performance in the tournament using Time Series Analysis.

***Note:*** *The above content was curated using Qubole’s Big Data Activation Platform that offers a choice of cloud, big data engines, tools & technologies to activate Big Data in the cloud. You may test drive Qubole 14 days free at* [https://www.qubole.com/lp/testdrive/](https://www.qubole.com/lp/testdrive/)

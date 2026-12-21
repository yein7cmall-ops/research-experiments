`timescale 1ns/1ps
module tb;
  reg clk=0,rst=1;reg [1:0] op=0;reg [23:0] data=0;wire [1:0] phase,station;wire answer;wire [39:0] values;
  carry core(clk,rst,op,data,phase,station,answer,values);
  always #5 clk=~clk;
  reg [23:0] offer,view,result;reg [1:0] chosen;reg side;reg [39:0] nextValues;
  integer fd,n=0,sessions=0,rc;
  task send(input [1:0] cmd,input [23:0] payload);begin op=cmd;data=payload;@(negedge clk);end endtask
  initial begin #100000000;$fatal(1,"timeout");end
  initial begin
    fd=$fopen("vectors.in","r");if(!fd)$fatal(1,"input");
    @(negedge clk);
    while(!$feof(fd))begin
      rc=$fscanf(fd,"%h %h %h %h %h %h\n",offer,view,result,chosen,side,nextValues);
      if(rc!=6)$fatal(1,"truncated record at %0d",n);
      if(offer[2])begin
        rst=1;send(0,0);rst=0;repeat(256)send(0,0);sessions=sessions+1;
        if(values!==0)$fatal(1,"values not cleared");
      end
      if(phase!==0)$fatal(1,"not ready");
      // No way for the DUT to see view prior to station selection, or cost prior to side selection.
      send(1,offer);
      if(phase!==1 || station!==chosen)$fatal(1,"station at %d got %d expected %d",n,station,chosen);
      if(n%13==0)begin send(3,24'hffffff);if(phase!==1)$fatal(1,"early reward accepted");end
      send(2,view);
      if(phase!==2 || answer!==side)$fatal(1,"side at %d got %d expected %d",n,answer,side);
      send(3,result);
      if(phase!==0 || values!==nextValues)$fatal(1,"value trace %d got %h expected %h",n,values,nextValues);
      n=n+1;
    end
    $display("PASS RTL %0d sessions %0d decisions",sessions,n);$finish;
  end
endmodule

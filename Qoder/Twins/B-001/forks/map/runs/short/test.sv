`timescale 1ns/1ps
module test;
reg clk=0,rst=1,start=0;always #5 clk=~clk;
reg [7:0] op;reg [255:0] payload;reg [6:0] idx;wire done;wire [47:0] word;
learn dut(clk,rst,start,op,payload,32'h0,1'b0,idx,done,word);
integer fd,out,src,dst,i,pages=0;reg [255:0] store[1:9];reg [287:0] capture;
initial begin
 fd=$fopen("commands.in","r");out=$fopen("sim.hex","w");if(!fd||!out)$fatal(1,"files");
 repeat(5)@(negedge clk);rst=0;
 while($fscanf(fd,"%h %h %d %d\n",op,payload,src,dst)==4)begin
  if(src!=0)payload=store[src];
  for(i=0;i<128;i=i+1)begin
   idx=i;start=1;@(negedge clk);start=0;while(!done)@(negedge clk);
   if(^word===1'bx||word===48'hbad0bad0bad0)$fatal(1,"bad page %0d word %0d",pages,i);
   if(i<6)capture[48*i+:48]=word;
   $fdisplay(out,"%012h",word);
  end
  if(dst!=0)store[dst]=capture[255:0];pages=pages+1;
 end
 $fclose(out);$display("B001 MAP pages=%0d",pages);$finish;end
 initial #30000000 $fatal(1,"timeout");
endmodule
